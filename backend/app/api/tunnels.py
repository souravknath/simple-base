import asyncio
import base64
import json
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timezone
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
    status,
)

from app.core.security import decode_access_token, get_current_user
from app.models.models import User
from app.schemas.schemas import TunnelInfoResponse

router = APIRouter(tags=["tunnels"])


@dataclass
class ActiveTunnel:
    tunnel_id: str
    user_id: UUID
    name: str
    websocket: WebSocket
    connected_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    pending: dict[str, asyncio.Future] = field(default_factory=dict)


# In-memory tunnel registry (single control-plane instance)
_tunnels: dict[str, ActiveTunnel] = {}


@router.get("/api/tunnels", response_model=list[TunnelInfoResponse])
async def list_tunnels(current_user: User = Depends(get_current_user)) -> list[TunnelInfoResponse]:
    return [
        TunnelInfoResponse(
            tunnel_id=t.tunnel_id,
            name=t.name,
            container_url=f"http://backend:8000/tunnel/{t.tunnel_id}/",
            connected_at=t.connected_at,
        )
        for t in _tunnels.values()
        if t.user_id == current_user.id
    ]


@router.websocket("/ws/tunnel/{name}")
async def register_tunnel(
    websocket: WebSocket,
    name: str,
    token: str = Query(...),
) -> None:
    try:
        user_id = decode_access_token(token)
    except HTTPException:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await websocket.accept()
    tunnel_id = secrets.token_hex(6)
    tunnel = ActiveTunnel(tunnel_id=tunnel_id, user_id=user_id, name=name, websocket=websocket)
    _tunnels[tunnel_id] = tunnel

    await websocket.send_text(
        json.dumps(
            {
                "type": "registered",
                "tunnel_id": tunnel_id,
                "container_url": f"http://backend:8000/tunnel/{tunnel_id}/",
            }
        )
    )

    try:
        while True:
            raw = await websocket.receive_text()
            msg = json.loads(raw)
            if msg.get("type") == "response":
                req_id = msg.get("request_id")
                fut = tunnel.pending.pop(req_id, None)
                if fut and not fut.done():
                    fut.set_result(msg)
    except WebSocketDisconnect:
        pass
    finally:
        _tunnels.pop(tunnel_id, None)
        for fut in tunnel.pending.values():
            if not fut.done():
                fut.set_exception(RuntimeError("Tunnel disconnected"))


@router.api_route(
    "/tunnel/{tunnel_id}/{path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"],
)
async def forward_tunnel_http(tunnel_id: str, path: str, request: Request) -> Response:
    tunnel = _tunnels.get(tunnel_id)
    if tunnel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tunnel not active")

    req_id = secrets.token_hex(8)
    body = await request.body()
    query = str(request.url.query)
    target_path = f"/{path}" + (f"?{query}" if query else "")

    loop = asyncio.get_running_loop()
    fut: asyncio.Future = loop.create_future()
    tunnel.pending[req_id] = fut

    headers = {
        k: v
        for k, v in request.headers.items()
        if k.lower() not in {"host", "connection", "content-length"}
    }

    await tunnel.websocket.send_text(
        json.dumps(
            {
                "type": "request",
                "request_id": req_id,
                "method": request.method,
                "path": target_path,
                "headers": headers,
                "body_b64": base64.b64encode(body).decode("ascii"),
            }
        )
    )

    try:
        resp_msg = await asyncio.wait_for(fut, timeout=30.0)
    except TimeoutError as exc:
        tunnel.pending.pop(req_id, None)
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail="Tunnel timeout") from exc

    resp_headers = {
        k: v
        for k, v in (resp_msg.get("headers") or {}).items()
        if k.lower() not in {"transfer-encoding", "content-encoding", "content-length", "connection"}
    }
    resp_body = base64.b64decode(resp_msg.get("body_b64") or "")
    return Response(
        content=resp_body,
        status_code=int(resp_msg.get("status_code", 200)),
        headers=resp_headers,
    )
