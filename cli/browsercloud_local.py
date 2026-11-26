#!/usr/bin/env python3
"""
BrowserCloud Local Testing Tunnel CLI (like BrowserStack Local).

Exposes a local HTTP server (e.g. http://localhost:3000) to remote BrowserCloud
browser containers over an authenticated WebSocket reverse tunnel.

Usage:
    python cli/browsercloud_local.py --port 3000 --token <YOUR_JWT>
"""

import argparse
import asyncio
import base64
import json
import sys

import httpx
import websockets


async def run_tunnel(server: str, local_host: str, local_port: int, name: str, token: str) -> None:
    ws_base = server.replace("https://", "wss://").replace("http://", "ws://").rstrip("/")
    ws_url = f"{ws_base}/ws/tunnel/{name}?token={token}"
    local_base = f"http://{local_host}:{local_port}"

    print(f"Connecting BrowserCloud Local tunnel to {ws_base} -> {local_base} ...")

    async with websockets.connect(ws_url, max_size=None) as ws, httpx.AsyncClient(
        timeout=25.0, follow_redirects=False
    ) as client:
        async for raw in ws:
            msg = json.loads(raw)
            msg_type = msg.get("type")

            if msg_type == "registered":
                print("Tunnel connected!")
                print(f"  Tunnel ID     : {msg['tunnel_id']}")
                print(f"  Container URL : {msg['container_url']}")
                print("Paste the Container URL into BrowserCloud to test your local app.")
                continue

            if msg_type == "request":
                req_id = msg["request_id"]
                method = msg["method"]
                path = msg["path"]
                headers = msg.get("headers") or {}
                body = base64.b64decode(msg.get("body_b64") or "")
                try:
                    resp = await client.request(
                        method=method,
                        url=f"{local_base}{path}",
                        headers=headers,
                        content=body,
                    )
                    payload = {
                        "type": "response",
                        "request_id": req_id,
                        "status_code": resp.status_code,
                        "headers": dict(resp.headers),
                        "body_b64": base64.b64encode(resp.content).decode("ascii"),
                    }
                except Exception as exc:
                    payload = {
                        "type": "response",
                        "request_id": req_id,
                        "status_code": 502,
                        "headers": {"content-type": "text/plain"},
                        "body_b64": base64.b64encode(
                            f"Local target unreachable ({local_base}{path}): {exc}".encode()
                        ).decode("ascii"),
                    }
                await ws.send(json.dumps(payload))


def main() -> None:
    parser = argparse.ArgumentParser(description="BrowserCloud Local Testing Tunnel")
    parser.add_argument("--port", type=int, required=True, help="Local port to expose (e.g. 3000)")
    parser.add_argument("--host", default="127.0.0.1", help="Local host (default: 127.0.0.1)")
    parser.add_argument("--server", default="http://localhost:8000", help="BrowserCloud API URL")
    parser.add_argument("--name", default="local-dev", help="Friendly tunnel name")
    parser.add_argument("--token", required=True, help="JWT access token from BrowserCloud UI")
    args = parser.parse_args()

    try:
        asyncio.run(run_tunnel(args.server, args.host, args.port, args.name, args.token))
    except KeyboardInterrupt:
        print("\nTunnel closed.")
        sys.exit(0)


if __name__ == "__main__":
    main()
