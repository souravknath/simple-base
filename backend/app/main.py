import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth, browsers, grid, lowcode, projects, quality, sessions, tunnels, ws
from app.core.config import get_settings
from app.core.database import init_db
from app.services.reaper import reaper_loop
from app.services.warm_pool import get_warm_pool

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await init_db()
    stop_event = asyncio.Event()
    reaper_task = asyncio.create_task(reaper_loop(stop_event))
    pool_task = asyncio.create_task(get_warm_pool().refill_loop(stop_event))
    try:
        yield
    finally:
        stop_event.set()
        await asyncio.gather(reaper_task, pool_task, return_exceptions=True)


app = FastAPI(
    title="BrowserCloud Live & Automated Testing API",
    version="0.2.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(browsers.router)
app.include_router(sessions.router)
app.include_router(ws.router)
app.include_router(grid.router)
app.include_router(tunnels.router)
app.include_router(quality.router)
app.include_router(lowcode.router)
app.include_router(projects.router)


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
