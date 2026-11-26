import logging
import secrets
import shutil
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.database import get_db, get_redis
from app.core.security import get_current_user
from app.models.models import (
    AccessibilityReport,
    Artifact,
    BrowserImage,
    BrowserSession,
    User,
    VisualBaseline,
)
from app.schemas.schemas import (
    ArtifactResponse,
    CreateSessionRequest,
    ResizeSessionRequest,
    ReviewSessionRequest,
    SessionResponse,
    TestStatsResponse,
)
from app.services.orchestrator import DockerOrchestrator, get_orchestrator
from app.services.warm_pool import WarmContainerPool, get_warm_pool

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/sessions", tags=["sessions"])
settings = get_settings()


def _serialize_session(
    sess: BrowserSession, ws_token: str | None = None, artifact_count: int = 0
) -> SessionResponse:
    return SessionResponse(
        id=sess.id,
        browser_image_id=sess.browser_image_id,
        browser_name=sess.browser_image.name if sess.browser_image else None,
        browser_display_name=sess.browser_image.display_name if sess.browser_image else None,
        browser_version=sess.browser_image.version if sess.browser_image else None,
        status=sess.status,
        start_url=sess.start_url,
        width=sess.width,
        height=sess.height,
        device_name=sess.device_name,
        user_agent=sess.user_agent,
        is_recording=sess.is_recording,
        test_name=sess.test_name,
        test_status=sess.test_status,
        notes=sess.notes,
        lowcode_test_id=sess.lowcode_test_id,
        artifact_count=artifact_count,
        stream_protocol=settings.stream_protocol,
        started_at=sess.started_at,
        ended_at=sess.ended_at,
        ws_token=ws_token,
    )


async def _issue_ws_token(session_id: UUID) -> str:
    redis = get_redis()
    token = secrets.token_urlsafe(32)
    await redis.setex(f"ws:token:{token}", 300, str(session_id))
    return token


async def _get_owned_session(
    session_id: UUID, user: User, db: AsyncSession
) -> BrowserSession:
    result = await db.execute(
        select(BrowserSession)
        .options(selectinload(BrowserSession.browser_image), selectinload(BrowserSession.artifacts))
        .where(BrowserSession.id == session_id, BrowserSession.user_id == user.id)
    )
    sess = result.scalar_one_or_none()
    if sess is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    return sess


async def _save_recording_artifact(
    sess: BrowserSession, mp4_bytes: bytes, db: AsyncSession
) -> Artifact:
    storage_dir = Path(settings.artifact_storage_dir) / str(sess.id)
    storage_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    file_name = f"recording_{ts}.mp4"
    file_path = storage_dir / file_name
    file_path.write_bytes(mp4_bytes)

    artifact = Artifact(
        session_id=sess.id,
        artifact_type="video",
        file_name=file_name,
        file_path=str(file_path),
    )
    db.add(artifact)
    await db.commit()
    await db.refresh(artifact)
    return artifact


@router.get("/stats", response_model=TestStatsResponse)
async def get_test_stats(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TestStatsResponse:
    total_tests = (
        await db.scalar(
            select(func.count(BrowserSession.id)).where(BrowserSession.user_id == current_user.id)
        )
        or 0
    )
    running_tests = (
        await db.scalar(
            select(func.count(BrowserSession.id)).where(
                BrowserSession.user_id == current_user.id,
                BrowserSession.status.in_(["starting", "running"]),
            )
        )
        or 0
    )
    passed_tests = (
        await db.scalar(
            select(func.count(BrowserSession.id)).where(
                BrowserSession.user_id == current_user.id,
                BrowserSession.test_status == "passed",
            )
        )
        or 0
    )
    failed_tests = (
        await db.scalar(
            select(func.count(BrowserSession.id)).where(
                BrowserSession.user_id == current_user.id,
                BrowserSession.test_status == "failed",
            )
        )
        or 0
    )
    total_screenshots = (
        await db.scalar(
            select(func.count(Artifact.id))
            .join(BrowserSession, Artifact.session_id == BrowserSession.id)
            .where(
                BrowserSession.user_id == current_user.id,
                Artifact.artifact_type == "screenshot",
            )
        )
        or 0
    )
    total_videos = (
        await db.scalar(
            select(func.count(Artifact.id))
            .join(BrowserSession, Artifact.session_id == BrowserSession.id)
            .where(
                BrowserSession.user_id == current_user.id,
                Artifact.artifact_type == "video",
            )
        )
        or 0
    )
    return TestStatsResponse(
        total_tests=total_tests,
        running_tests=running_tests,
        passed_tests=passed_tests,
        failed_tests=failed_tests,
        total_screenshots=total_screenshots,
        total_videos=total_videos,
    )


@router.get("", response_model=list[SessionResponse])
async def list_sessions(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[SessionResponse]:
    result = await db.execute(
        select(BrowserSession)
        .options(
            selectinload(BrowserSession.browser_image),
            selectinload(BrowserSession.artifacts),
        )
        .where(BrowserSession.user_id == current_user.id)
        .order_by(BrowserSession.started_at.desc())
        .limit(100)
    )
    sessions = result.scalars().all()
    return [_serialize_session(s, artifact_count=len(s.artifacts)) for s in sessions]


@router.post("", response_model=SessionResponse, status_code=status.HTTP_201_CREATED)
async def create_session(
    payload: CreateSessionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    orch: DockerOrchestrator = Depends(get_orchestrator),
    pool: WarmContainerPool = Depends(get_warm_pool),
) -> SessionResponse:
    active_count = await db.scalar(
        select(func.count(BrowserSession.id)).where(
            BrowserSession.user_id == current_user.id,
            BrowserSession.status.in_(["starting", "running"]),
        )
    )
    if (active_count or 0) >= current_user.max_concurrent_sessions:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Maximum concurrent sessions ({current_user.max_concurrent_sessions}) reached",
        )

    browser = await db.get(BrowserImage, payload.browser_image_id)
    if browser is None or not browser.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Browser image not available"
        )

    start_url = payload.start_url.strip()
    if not start_url.startswith(("http://", "https://")):
        start_url = f"https://{start_url}"

    sess = BrowserSession(
        user_id=current_user.id,
        browser_image_id=browser.id,
        status="starting",
        start_url=start_url,
        width=payload.width,
        height=payload.height,
        device_name=payload.device_name,
        user_agent=payload.user_agent,
        test_name=payload.test_name,
    )
    db.add(sess)
    await db.commit()
    await db.refresh(sess)

    try:
        info = None
        if not payload.user_agent and start_url == "about:blank":
            info = await pool.claim(browser.docker_image)

        if info is None:
            info = await orch.start_session_container(
                session_id=str(sess.id),
                docker_image=browser.docker_image,
                start_url=start_url,
                width=payload.width,
                height=payload.height,
                user_agent=payload.user_agent,
            )

        sess.container_id = info.container_id
        sess.container_name = info.container_name
        sess.container_ip = info.container_ip
        sess.ws_port = info.ws_port
        sess.cdp_port = info.cdp_port
        sess.status = "running"

        if payload.auto_record:
            try:
                await orch.start_recording(info.container_id)
                sess.is_recording = True
            except Exception as rec_exc:
                logger.warning("Auto-record failed to start for session %s: %s", sess.id, rec_exc)

        await db.commit()
    except Exception as exc:
        sess.status = "failed"
        sess.ended_at = datetime.now(timezone.utc)
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to start browser container: {exc}",
        ) from exc

    redis = get_redis()
    await redis.setex(
        f"session:heartbeat:{sess.id}", settings.session_idle_timeout_seconds, "1"
    )
    ws_token = await _issue_ws_token(sess.id)

    sess.browser_image = browser
    return _serialize_session(sess, ws_token=ws_token)


@router.get("/{session_id}", response_model=SessionResponse)
async def get_session(
    session_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SessionResponse:
    sess = await _get_owned_session(session_id, current_user, db)
    ws_token = await _issue_ws_token(sess.id) if sess.status == "running" else None
    return _serialize_session(sess, ws_token=ws_token, artifact_count=len(sess.artifacts))


@router.patch("/{session_id}/review", response_model=SessionResponse)
async def review_session(
    session_id: UUID,
    payload: ReviewSessionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SessionResponse:
    sess = await _get_owned_session(session_id, current_user, db)
    if payload.test_name is not None:
        sess.test_name = payload.test_name
    if payload.test_status is not None:
        sess.test_status = payload.test_status
    if payload.notes is not None:
        sess.notes = payload.notes
    await db.commit()
    return _serialize_session(sess, artifact_count=len(sess.artifacts))


@router.post("/{session_id}/heartbeat", status_code=status.HTTP_204_NO_CONTENT)
async def heartbeat_session(
    session_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    sess = await _get_owned_session(session_id, current_user, db)
    if sess.status != "running":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Session is not running")
    redis = get_redis()
    await redis.setex(
        f"session:heartbeat:{sess.id}", settings.session_idle_timeout_seconds, "1"
    )


@router.post("/{session_id}/resize", response_model=SessionResponse)
async def resize_session(
    session_id: UUID,
    payload: ResizeSessionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    orch: DockerOrchestrator = Depends(get_orchestrator),
) -> SessionResponse:
    sess = await _get_owned_session(session_id, current_user, db)
    if sess.status != "running" or not sess.container_id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Session is not running")

    await orch.resize_session(sess.container_id, payload.width, payload.height)
    sess.width = payload.width
    sess.height = payload.height
    await db.commit()
    return _serialize_session(sess, artifact_count=len(sess.artifacts))


@router.post("/{session_id}/screenshot", response_model=ArtifactResponse, status_code=status.HTTP_201_CREATED)
async def take_screenshot(
    session_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    orch: DockerOrchestrator = Depends(get_orchestrator),
) -> ArtifactResponse:
    sess = await _get_owned_session(session_id, current_user, db)
    if sess.status != "running" or not sess.container_id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Session is not running")

    png_bytes = await orch.capture_screenshot(sess.container_id)
    storage_dir = Path(settings.artifact_storage_dir) / str(sess.id)
    storage_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    file_name = f"screenshot_{ts}.png"
    file_path = storage_dir / file_name
    file_path.write_bytes(png_bytes)

    artifact = Artifact(
        session_id=sess.id,
        artifact_type="screenshot",
        file_name=file_name,
        file_path=str(file_path),
    )
    db.add(artifact)
    await db.commit()
    await db.refresh(artifact)
    return ArtifactResponse.model_validate(artifact)


@router.post("/{session_id}/recording/start", response_model=SessionResponse)
async def start_recording(
    session_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    orch: DockerOrchestrator = Depends(get_orchestrator),
) -> SessionResponse:
    sess = await _get_owned_session(session_id, current_user, db)
    if sess.status != "running" or not sess.container_id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Session is not running")

    await orch.start_recording(sess.container_id)
    sess.is_recording = True
    await db.commit()
    return _serialize_session(sess, artifact_count=len(sess.artifacts))


@router.post(
    "/{session_id}/recording/stop",
    response_model=ArtifactResponse,
    status_code=status.HTTP_201_CREATED,
)
async def stop_recording(
    session_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    orch: DockerOrchestrator = Depends(get_orchestrator),
) -> ArtifactResponse:
    sess = await _get_owned_session(session_id, current_user, db)
    if sess.status != "running" or not sess.container_id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Session is not running")

    mp4_bytes = await orch.stop_recording(sess.container_id)
    sess.is_recording = False
    artifact = await _save_recording_artifact(sess, mp4_bytes, db)
    return ArtifactResponse.model_validate(artifact)


@router.get("/{session_id}/artifacts", response_model=list[ArtifactResponse])
async def list_artifacts(
    session_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ArtifactResponse]:
    await _get_owned_session(session_id, current_user, db)
    result = await db.execute(
        select(Artifact)
        .where(Artifact.session_id == session_id)
        .order_by(Artifact.created_at.desc())
    )
    return [ArtifactResponse.model_validate(a) for a in result.scalars().all()]


@router.get("/{session_id}/artifacts/{artifact_id}/download")
async def download_artifact(
    session_id: UUID,
    artifact_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    await _get_owned_session(session_id, current_user, db)
    result = await db.execute(
        select(Artifact).where(
            Artifact.id == artifact_id, Artifact.session_id == session_id
        )
    )
    artifact = result.scalar_one_or_none()
    if artifact is None or not Path(artifact.file_path).exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Artifact not found")

    media_type = "video/mp4" if artifact.artifact_type == "video" else "image/png"
    return FileResponse(artifact.file_path, filename=artifact.file_name, media_type=media_type)


@router.delete("/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def stop_session(
    session_id: UUID,
    permanent: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    orch: DockerOrchestrator = Depends(get_orchestrator),
) -> None:
    sess = await _get_owned_session(session_id, current_user, db)

    # Auto-save active recording before tearing down the container (unless permanently deleting)
    if not permanent and sess.is_recording and sess.container_id:
        try:
            mp4_bytes = await orch.stop_recording(sess.container_id)
            await _save_recording_artifact(sess, mp4_bytes, db)
        except Exception as exc:
            logger.warning("Could not finalize recording on stop for %s: %s", sess.id, exc)

    if sess.container_id:
        await orch.stop_session_container(sess.container_id)

    redis = get_redis()
    await redis.delete(f"session:heartbeat:{sess.id}")

    if permanent:
        artifact_ids = [a.id for a in sess.artifacts]
        if artifact_ids:
            await db.execute(
                delete(VisualBaseline).where(VisualBaseline.artifact_id.in_(artifact_ids))
            )
        await db.execute(
            delete(AccessibilityReport).where(AccessibilityReport.session_id == sess.id)
        )
        await db.delete(sess)
        await db.commit()
        shutil.rmtree(Path(settings.artifact_storage_dir) / str(sess.id), ignore_errors=True)
        return

    sess.status = "stopped"
    sess.is_recording = False
    sess.ended_at = datetime.now(timezone.utc)
    await db.commit()
