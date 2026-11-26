import asyncio
import logging
from uuid import UUID

import httpx
import websockets
from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db, get_redis
from app.models.models import BrowserSession

logger = logging.getLogger(__name__)
router = APIRouter(tags=["grid"])


@router.websocket("/ws/grid/{session_id}/cdp")
async def session_cdp_ws(
    websocket: WebSocket,
    session_id: UUID,
    token: str = Query(...),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Authenticated Chrome DevTools Protocol (CDP) WebSocket proxy for Playwright/Puppeteer."""
    redis = get_redis()
    stored_session_id = await redis.get(f"ws:token:{token}")
    if stored_session_id != str(session_id):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    result = await db.execute(select(BrowserSession).where(BrowserSession.id == session_id))
    sess = result.scalar_one_or_none()
    if sess is None or sess.status != "running" or not sess.container_ip:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    # Discover container's CDP browser WebSocket debugger URL
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(
                f"http://{sess.container_ip}:{sess.cdp_port}/json/version",
                headers={"Host": "127.0.0.1:9223"},
            )
            resp.raise_for_status()
            debugger_url: str = resp.json()["webSocketDebuggerUrl"]
            debugger_url = debugger_url.replace("ws://127.0.0.1:9223", f"ws://{sess.container_ip}:{sess.cdp_port}")
            debugger_url = debugger_url.replace("ws://127.0.0.1:", f"ws://{sess.container_ip}:")
            debugger_url = debugger_url.replace("ws://localhost:", f"ws://{sess.container_ip}:")
    except Exception as exc:
        logger.warning("Failed discovering CDP URL for session %s: %s", session_id, exc)
        await websocket.close(code=status.WS_1011_INTERNAL_ERROR)
        return

    await websocket.accept()
    try:
        async with websockets.connect(debugger_url, max_size=None) as upstream_ws:

            async def client_to_upstream() -> None:
                try:
                    while True:
                        text = await websocket.receive_text()
                        await upstream_ws.send(text)
                except WebSocketDisconnect:
                    pass

            async def upstream_to_client() -> None:
                try:
                    async for msg in upstream_ws:
                        if isinstance(msg, bytes):
                            await websocket.send_bytes(msg)
                        else:
                            await websocket.send_text(msg)
                except websockets.ConnectionClosed:
                    pass

            t1 = asyncio.create_task(client_to_upstream())
            t2 = asyncio.create_task(upstream_to_client())
            _done, pending = await asyncio.wait({t1, t2}, return_when=asyncio.FIRST_COMPLETED)
            for t in pending:
                t.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
    except Exception as exc:
        logger.warning("CDP proxy error for session %s: %s", session_id, exc)
    finally:
        try:
            await websocket.close()
        except Exception:
            pass
