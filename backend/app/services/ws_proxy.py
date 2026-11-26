import asyncio
import logging

import websockets
from fastapi import WebSocket, WebSocketDisconnect

logger = logging.getLogger(__name__)


async def proxy_vnc_websocket(client_ws: WebSocket, target_host: str, target_port: int) -> None:
    target_url = f"ws://{target_host}:{target_port}"

    requested_subprotocols = client_ws.headers.get("sec-websocket-protocol", "")
    subprotocol = "binary" if "binary" in requested_subprotocols else None
    await client_ws.accept(subprotocol=subprotocol)

    try:
        async with websockets.connect(
            target_url,
            subprotocols=["binary"],
            max_size=None,
            ping_interval=20,
            ping_timeout=20,
        ) as upstream_ws:

            async def client_to_upstream() -> None:
                try:
                    while True:
                        msg = await client_ws.receive()
                        if msg["type"] == "websocket.disconnect":
                            break
                        if msg.get("bytes") is not None:
                            await upstream_ws.send(msg["bytes"])
                        elif msg.get("text") is not None:
                            await upstream_ws.send(msg["text"])
                except WebSocketDisconnect:
                    pass

            async def upstream_to_client() -> None:
                try:
                    async for data in upstream_ws:
                        if isinstance(data, bytes):
                            await client_ws.send_bytes(data)
                        else:
                            await client_ws.send_text(data)
                except websockets.ConnectionClosed:
                    pass

            task_c2u = asyncio.create_task(client_to_upstream())
            task_u2c = asyncio.create_task(upstream_to_client())
            done, pending = await asyncio.wait(
                {task_c2u, task_u2c}, return_when=asyncio.FIRST_COMPLETED
            )
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
    except Exception as exc:
        logger.warning("WebSocket proxy error for %s: %s", target_url, exc)
    finally:
        try:
            await client_ws.close()
        except Exception:
            pass
