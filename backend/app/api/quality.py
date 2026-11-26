import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.models import (
    AccessibilityReport,
    Artifact,
    BrowserSession,
    User,
    VisualBaseline,
)
from app.services.a11y_scanner import run_cdp_accessibility_audit
from app.services.visual_diff import compute_visual_diff, read_artifact_bytes

router = APIRouter(prefix="/api/quality", tags=["quality"])
settings = get_settings()


class CreateBaselineRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    artifact_id: UUID


class BaselineResponse(BaseModel):
    id: UUID
    name: str
    url: str
    width: int
    height: int
    artifact_id: UUID
    created_at: datetime

    model_config = {"from_attributes": True}


class VisualCompareRequest(BaseModel):
    baseline_id: UUID
    target_artifact_id: UUID


class VisualCompareResponse(BaseModel):
    diff_percentage: float
    changed_pixels: int
    total_pixels: int
    status: str  # passed | changed
    diff_artifact_id: UUID
    session_id: UUID


class AccessibilityIssue(BaseModel):
    id: str
    impact: str
    rule: str
    selector: str
    detail: str


class AccessibilityReportResponse(BaseModel):
    id: UUID
    session_id: UUID
    url: str
    score: int
    total_issues: int
    issues: list[AccessibilityIssue]
    created_at: datetime


class BugReportWebhookRequest(BaseModel):
    session_id: UUID
    webhook_url: str = Field(min_length=8, max_length=1024)
    title: str = Field(min_length=1, max_length=255)
    description: str = Field(default="", max_length=4000)


@router.get("/baselines", response_model=list[BaselineResponse])
async def list_baselines(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[BaselineResponse]:
    res = await db.execute(
        select(VisualBaseline)
        .where(VisualBaseline.user_id == current_user.id)
        .order_by(VisualBaseline.created_at.desc())
    )
    return [BaselineResponse.model_validate(b) for b in res.scalars().all()]


@router.post("/baselines", response_model=BaselineResponse, status_code=status.HTTP_201_CREATED)
async def create_baseline(
    payload: CreateBaselineRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> BaselineResponse:
    art_res = await db.execute(
        select(Artifact)
        .options(selectinload(Artifact.session))
        .where(Artifact.id == payload.artifact_id)
    )
    art = art_res.scalar_one_or_none()
    if art is None or art.session.user_id != current_user.id or art.artifact_type != "screenshot":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Screenshot artifact not found")

    baseline = VisualBaseline(
        user_id=current_user.id,
        name=payload.name,
        url=art.session.start_url,
        width=art.session.width,
        height=art.session.height,
        artifact_id=art.id,
    )
    db.add(baseline)
    await db.commit()
    await db.refresh(baseline)
    return BaselineResponse.model_validate(baseline)


@router.post("/visual/compare", response_model=VisualCompareResponse)
async def compare_visual(
    payload: VisualCompareRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> VisualCompareResponse:
    baseline = await db.get(VisualBaseline, payload.baseline_id)
    if baseline is None or baseline.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Baseline not found")

    base_art = await db.get(Artifact, baseline.artifact_id)
    target_res = await db.execute(
        select(Artifact)
        .options(selectinload(Artifact.session))
        .where(Artifact.id == payload.target_artifact_id)
    )
    target_art = target_res.scalar_one_or_none()

    if base_art is None or target_art is None or target_art.session.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Screenshot artifact not found")

    diff_pct, changed_px, total_px, diff_png = compute_visual_diff(
        read_artifact_bytes(base_art.file_path),
        read_artifact_bytes(target_art.file_path),
    )

    storage_dir = Path(settings.artifact_storage_dir) / str(target_art.session_id)
    storage_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    file_name = f"visual_diff_{ts}.png"
    file_path = storage_dir / file_name
    file_path.write_bytes(diff_png)

    diff_art = Artifact(
        session_id=target_art.session_id,
        artifact_type="visual_diff",
        file_name=file_name,
        file_path=str(file_path),
    )
    db.add(diff_art)
    await db.commit()
    await db.refresh(diff_art)

    return VisualCompareResponse(
        diff_percentage=diff_pct,
        changed_pixels=changed_px,
        total_pixels=total_px,
        status="passed" if diff_pct < 0.5 else "changed",
        diff_artifact_id=diff_art.id,
        session_id=target_art.session_id,
    )


@router.post(
    "/sessions/{session_id}/accessibility",
    response_model=AccessibilityReportResponse,
    status_code=status.HTTP_201_CREATED,
)
async def run_accessibility_scan(
    session_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AccessibilityReportResponse:
    res = await db.execute(
        select(BrowserSession).where(
            BrowserSession.id == session_id, BrowserSession.user_id == current_user.id
        )
    )
    sess = res.scalar_one_or_none()
    if sess is None or sess.status != "running" or not sess.container_ip:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Session must be running (Chrome/Edge) to run an accessibility audit",
        )

    try:
        audit = await run_cdp_accessibility_audit(sess.container_ip, sess.cdp_port)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Accessibility scan failed (Chrome/Edge CDP required): {exc}",
        ) from exc

    report = AccessibilityReport(
        session_id=sess.id,
        url=audit.get("url") or sess.start_url,
        score=int(audit.get("score", 100)),
        total_issues=int(audit.get("total_issues", 0)),
        issues_json=json.dumps(audit.get("issues", [])),
    )
    db.add(report)
    await db.commit()
    await db.refresh(report)

    return AccessibilityReportResponse(
        id=report.id,
        session_id=report.session_id,
        url=report.url,
        score=report.score,
        total_issues=report.total_issues,
        issues=[AccessibilityIssue(**i) for i in audit.get("issues", [])],
        created_at=report.created_at,
    )


@router.get(
    "/sessions/{session_id}/accessibility",
    response_model=list[AccessibilityReportResponse],
)
async def list_accessibility_reports(
    session_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[AccessibilityReportResponse]:
    res = await db.execute(
        select(BrowserSession).where(
            BrowserSession.id == session_id, BrowserSession.user_id == current_user.id
        )
    )
    if res.scalar_one_or_none() is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")

    reps = await db.execute(
        select(AccessibilityReport)
        .where(AccessibilityReport.session_id == session_id)
        .order_by(AccessibilityReport.created_at.desc())
    )
    out = []
    for r in reps.scalars().all():
        issues = [AccessibilityIssue(**i) for i in json.loads(r.issues_json or "[]")]
        out.append(
            AccessibilityReportResponse(
                id=r.id,
                session_id=r.session_id,
                url=r.url,
                score=r.score,
                total_issues=r.total_issues,
                issues=issues,
                created_at=r.created_at,
            )
        )
    return out


@router.post("/report-bug")
async def send_bug_webhook(
    payload: BugReportWebhookRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    res = await db.execute(
        select(BrowserSession)
        .options(selectinload(BrowserSession.browser_image))
        .where(BrowserSession.id == payload.session_id, BrowserSession.user_id == current_user.id)
    )
    sess = res.scalar_one_or_none()
    if sess is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")

    browser_label = sess.browser_image.display_name if sess.browser_image else "Browser"
    text_body = (
        f"*[BrowserCloud Bug Report]* {payload.title}\n"
        f"• *URL:* {sess.start_url}\n"
        f"• *Browser:* {browser_label} ({sess.width}x{sess.height})\n"
        f"• *Status:* {sess.test_status}\n"
        f"• *Reported by:* {current_user.email}\n"
        f"• *Details:* {payload.description or sess.notes or 'N/A'}"
    )

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                payload.webhook_url,
                json={"text": text_body, "content": text_body},
            )
            resp.raise_for_status()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Webhook delivery failed: {exc}",
        ) from exc

    return {"status": "sent"}
