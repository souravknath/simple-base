from uuid import UUID

from fastapi import APIRouter, Depends, Query, WebSocket, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db, get_redis
from app.models.models import BrowserSession
from app.services.stream_adapter import get_stream_adapter

router = APIRouter(tags=["ws"])


@router.websocket("/ws/sessions/{session_id}")
async def session_vnc_ws(
    websocket: WebSocket,
    session_id: UUID,
    token: str = Query(...),
    db: AsyncSession = Depends(get_db),
) -> None:
    redis = get_redis()
    stored_session_id = await redis.get(f"ws:token:{token}")
    if stored_session_id != str(session_id):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    result = await db.execute(
        select(BrowserSession).where(BrowserSession.id == session_id)
    )
    sess = result.scalar_one_or_none()
    if sess is None or sess.status != "running" or not sess.container_ip:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    adapter = get_stream_adapter()
    await adapter.proxy(websocket, sess.container_ip, sess.ws_port)
