import asyncio
import json
import logging
from uuid import uuid4

from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import AsyncSessionLocal, get_redis
from app.models.models import BrowserImage
from app.services.orchestrator import ContainerInfo, get_orchestrator

logger = logging.getLogger(__name__)
settings = get_settings()


class WarmContainerPool:
    def _pool_key(self, docker_image: str) -> str:
        return f"warmpool:{docker_image}"

    async def claim(self, docker_image: str) -> ContainerInfo | None:
        if not settings.warm_pool_enabled:
            return None
        redis = get_redis()
        raw = await redis.lpop(self._pool_key(docker_image))
        if not raw:
            return None
        data = json.loads(raw)
        return ContainerInfo(
            container_id=data["container_id"],
            container_name=data["container_name"],
            container_ip=data["container_ip"],
            ws_port=data.get("ws_port", 6080),
            cdp_port=data.get("cdp_port", 9222),
        )

    async def refill_once(self) -> None:
        if not settings.warm_pool_enabled:
            return
        orch = get_orchestrator()
        redis = get_redis()

        async with AsyncSessionLocal() as db:
            res = await db.execute(select(BrowserImage).where(BrowserImage.is_active.is_(True)))
            images = list(res.scalars().all())

        for img in images:
            key = self._pool_key(img.docker_image)
            current = await redis.llen(key)
            needed = max(0, settings.warm_pool_size - current)
            for _ in range(needed):
                try:
                    warm_id = f"warm-{uuid4().hex[:8]}"
                    info = await orch.start_session_container(
                        session_id=warm_id,
                        docker_image=img.docker_image,
                        start_url="about:blank",
                        width=1280,
                        height=800,
                        extra_labels={"warm_pool": "true"},
                    )
                    await redis.rpush(
                        key,
                        json.dumps(
                            {
                                "container_id": info.container_id,
                                "container_name": info.container_name,
                                "container_ip": info.container_ip,
                                "ws_port": info.ws_port,
                                "cdp_port": info.cdp_port,
                            }
                        ),
                    )
                    logger.info("Pre-warmed container %s for %s", info.container_name, img.docker_image)
                except Exception as exc:
                    logger.warning("Failed pre-warming %s: %s", img.docker_image, exc)
                    break

    async def refill_loop(self, stop_event: asyncio.Event, interval_seconds: int = 30) -> None:
        logger.info("Warm pool loop started (enabled=%s)", settings.warm_pool_enabled)
        while not stop_event.is_set():
            try:
                await self.refill_once()
            except Exception as exc:
                logger.exception("Error in warm pool loop: %s", exc)
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
            except TimeoutError:
                continue


warm_pool = WarmContainerPool()


def get_warm_pool() -> WarmContainerPool:
    return warm_pool
