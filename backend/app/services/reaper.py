import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import AsyncSessionLocal, get_redis
from app.models.models import BrowserSession
from app.services.orchestrator import get_orchestrator

logger = logging.getLogger(__name__)
settings = get_settings()


async def reap_expired_sessions() -> None:
    orch = get_orchestrator()
    redis = get_redis()
    now = datetime.now(timezone.utc)
    max_age = timedelta(seconds=settings.session_max_duration_seconds)
    grace_period = timedelta(seconds=90)

    active_session_ids: set[str] = set()

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(BrowserSession).where(
                BrowserSession.status.in_(["starting", "running"])
            )
        )
        sessions = list(result.scalars().all())

        for sess in sessions:
            started_at = sess.started_at
            if started_at.tzinfo is None:
                started_at = started_at.replace(tzinfo=timezone.utc)

            age = now - started_at
            hb_key = f"session:heartbeat:{sess.id}"
            has_heartbeat = await redis.exists(hb_key)

            should_reap = age > max_age or (age > grace_period and not has_heartbeat)
            if should_reap:
                logger.info("Reaping expired/idle session %s", sess.id)
                if sess.container_id:
                    await orch.stop_session_container(sess.container_id)
                sess.status = "stopped"
                sess.is_recording = False
                sess.ended_at = now
                await redis.delete(hb_key)
            else:
                active_session_ids.add(str(sess.id))

        await db.commit()

    # Clean up orphaned containers not tied to an active session or warm pool
    try:
        managed = await orch.list_managed_containers()
        for container_id, session_id, is_warm in managed:
            if is_warm:
                continue
            if not session_id or session_id not in active_session_ids:
                logger.info("Removing orphaned container %s (session=%s)", container_id, session_id)
                await orch.stop_session_container(container_id)
    except Exception as exc:
        logger.debug("Skipping orphan container check (Docker unavailable?): %s", exc)


async def reaper_loop(stop_event: asyncio.Event, interval_seconds: int = 30) -> None:
    logger.info("Session reaper started (interval=%ss)", interval_seconds)
    while not stop_event.is_set():
        try:
            await reap_expired_sessions()
        except Exception as exc:
            logger.exception("Error in session reaper loop: %s", exc)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
        except TimeoutError:
            continue
    logger.info("Session reaper stopped")
