from collections.abc import AsyncGenerator

import redis.asyncio as aioredis
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings

settings = get_settings()

engine = create_async_engine(settings.database_url, echo=False, pool_pre_ping=True)
AsyncSessionLocal = async_sessionmaker(
    engine, class_=AsyncSession, expire_on_commit=False
)

redis_client: aioredis.Redis = aioredis.from_url(
    settings.redis_url, decode_responses=True
)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session


def get_redis() -> aioredis.Redis:
    return redis_client


async def init_db() -> None:
    from app.models.models import BrowserImage  # noqa: PLC0415

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # Safe additive migrations for existing PostgreSQL deployments
        if engine.dialect.name == "postgresql":
            for stmt in [
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS totp_secret VARCHAR(64)",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS totp_enabled BOOLEAN NOT NULL DEFAULT FALSE",
                "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS device_name VARCHAR(128)",
                "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS user_agent VARCHAR(512)",
                "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS is_recording BOOLEAN NOT NULL DEFAULT FALSE",
                "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS cdp_port INTEGER NOT NULL DEFAULT 9222",
                "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS test_name VARCHAR(255)",
                "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS test_status VARCHAR(32) NOT NULL DEFAULT 'unmarked'",
                "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS notes TEXT",
                "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS lowcode_test_id UUID",
                "ALTER TABLE lowcode_tests ADD COLUMN IF NOT EXISTS project_id UUID",
                "ALTER TABLE playwright_projects ADD COLUMN IF NOT EXISTS framework VARCHAR(32) NOT NULL DEFAULT 'playwright'",
            ]:
                await conn.execute(text(stmt))

    default_browsers = [
        {
            "name": "chrome",
            "display_name": "Google Chrome",
            "version": "latest",
            "docker_image": "browserstack-chrome:latest",
            "is_active": True,
        },
        {
            "name": "firefox",
            "display_name": "Mozilla Firefox",
            "version": "latest",
            "docker_image": "browserstack-firefox:latest",
            "is_active": True,
        },
        {
            "name": "edge",
            "display_name": "Microsoft Edge",
            "version": "latest",
            "docker_image": "browserstack-edge:latest",
            "is_active": True,
        },
    ]

    async with AsyncSessionLocal() as db:
        for item in default_browsers:
            existing = await db.execute(
                select(BrowserImage).where(
                    BrowserImage.name == item["name"],
                    BrowserImage.version == item["version"],
                )
            )
            if existing.scalar_one_or_none() is None:
                db.add(BrowserImage(**item))
        await db.commit()
