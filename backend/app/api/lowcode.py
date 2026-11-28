import asyncio
import json
import logging
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import AsyncSessionLocal, get_db, get_redis
from app.core.security import get_current_user
from app.models.models import (
    Artifact,
    BrowserImage,
    BrowserSession,
    LowCodeRun,
    LowCodeTest,
    PlaywrightProject,
    User,
)
from app.api.projects import write_recorded_test_files
from app.schemas.schemas import SessionResponse
from app.services.edge_case_engine import generate_edge_case_suggestions
from app.services.lowcode_engine import (
    execute_steps_via_cdp,
    export_to_playwright_ts,
    export_to_vitest_ts,
    fetch_recorded_steps_from_session,
    inject_recorder_into_session,
    render_html_report,
    start_persistent_recorder,
    stop_persistent_recorder,
)
from app.services.orchestrator import DockerOrchestrator, get_orchestrator

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/lowcode", tags=["lowcode"])
settings = get_settings()


class LowCodeStep(BaseModel):
    action: str = Field(default="click")  # goto | click | fill | select | check | press | assert_text | scroll | wait
    description: str = ""
    selectors: list[str] = Field(default_factory=list)
    pw_locator: str = ""
    text: str = ""
    value: str = ""
    fingerprint: dict[str, Any] = Field(default_factory=dict)
    timeout_ms: int = 15000


class CreateLowCodeTestRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str | None = None
    start_url: str = Field(min_length=1, max_length=2048)
    steps: list[LowCodeStep] = Field(default_factory=list)
    variables: dict[str, str] = Field(default_factory=dict)
    source_session_id: UUID | None = None
    project_id: UUID | None = None


class UpdateLowCodeTestRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    start_url: str | None = None
    steps: list[LowCodeStep] | None = None
    variables: dict[str, str] | None = None


class LowCodeTestResponse(BaseModel):
    id: UUID
    project_id: UUID | None = None
    name: str
    description: str | None = None
    start_url: str
    steps: list[dict[str, Any]]
    variables: dict[str, str]
    playwright_code: str
    vitest_code: str
    generated_files: list[str] = Field(default_factory=list)
    last_status: str
    last_session_id: UUID | None = None
    last_run_at: datetime | None = None
    created_at: datetime


class RunLowCodeRequest(BaseModel):
    browser_name: str = "chrome"  # chrome | edge
    width: int = 1280
    height: int = 800
    variables_override: dict[str, str] = Field(default_factory=dict)


class LowCodeRunResponse(BaseModel):
    id: UUID
    test_id: UUID
    session_id: UUID | None = None
    browser_name: str
    status: str  # passed | failed
    total_steps: int
    passed_steps: int
    failed_steps: int
    duration_ms: int
    step_results: list[dict[str, Any]]
    console_errors: list[str]
    created_at: datetime


def _serialize_test(t: LowCodeTest, generated_files: list[str] | None = None) -> LowCodeTestResponse:
    steps = json.loads(t.steps_json or "[]")
    variables = json.loads(t.variables_json or "{}")
    return LowCodeTestResponse(
        id=t.id,
        project_id=t.project_id,
        name=t.name,
        description=t.description,
        start_url=t.start_url,
        steps=steps,
        variables=variables,
        playwright_code=export_to_playwright_ts(t.name, t.start_url, steps, variables),
        vitest_code=export_to_vitest_ts(t.name, t.start_url, steps, variables),
        generated_files=generated_files or [],
        last_status=t.last_status,
        last_session_id=t.last_session_id,
        last_run_at=t.last_run_at,
        created_at=t.created_at,
    )


def _serialize_run(r: LowCodeRun) -> LowCodeRunResponse:
    report = json.loads(r.report_json or "{}")
    return LowCodeRunResponse(
        id=r.id,
        test_id=r.test_id,
        session_id=r.session_id,
        browser_name=r.browser_name,
        status=r.status,
        total_steps=r.total_steps,
        passed_steps=r.passed_steps,
        failed_steps=r.failed_steps,
        duration_ms=r.duration_ms,
        step_results=report.get("step_results", []),
        console_errors=report.get("console_errors", []),
        created_at=r.created_at,
    )


@router.post("/sessions/{session_id}/recorder/start")
async def start_step_recorder(
    session_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    res = await db.execute(
        select(BrowserSession).where(
            BrowserSession.id == session_id, BrowserSession.user_id == current_user.id
        )
    )
    sess = res.scalar_one_or_none()
    if sess is None or sess.status != "running" or not sess.container_ip:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Session must be running (Chrome/Edge) to record steps",
        )
    redis = get_redis()
    await redis.setex(f"recorder:steps:{session_id}", 3600, "[]")
    await redis.setex(f"recorder:active:{session_id}", 3600, "1")
    try:
        await inject_recorder_into_session(sess.container_ip, sess.cdp_port)
        start_persistent_recorder(str(session_id), sess.container_ip, sess.cdp_port)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to attach Low-Code recorder via CDP: {exc}",
        ) from exc
    return {"status": "recording_steps"}


def _merge_recorded_steps(
    existing: list[dict[str, Any]], incoming: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    merged = list(existing)
    for step in incoming:
        if (
            merged
            and step.get("action") == "fill"
            and merged[-1].get("action") == "fill"
            and (merged[-1].get("selectors") or [None])[0]
            == (step.get("selectors") or [None])[0]
        ):
            merged[-1] = step
        else:
            merged.append(step)
    return merged[-300:]


@router.get("/sessions/{session_id}/recorder/steps")
async def sync_recorded_steps(
    session_id: UUID,
    clear: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    res = await db.execute(
        select(BrowserSession).where(
            BrowserSession.id == session_id, BrowserSession.user_id == current_user.id
        )
    )
    sess = res.scalar_one_or_none()
    if sess is None or sess.status != "running" or not sess.container_ip:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Session not running")

    redis = get_redis()
    raw_stored = await redis.get(f"recorder:steps:{session_id}")
    stored: list[dict[str, Any]] = json.loads(raw_stored) if raw_stored else []
    is_active = (await redis.get(f"recorder:active:{session_id}")) == "1"

    try:
        drained = await fetch_recorded_steps_from_session(
            sess.container_ip,
            sess.cdp_port,
            clear=clear,
            auto_inject=is_active and not clear,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Could not read recorded steps: {exc}",
        ) from exc

    merged = _merge_recorded_steps(stored, drained)
    if clear:
        stop_persistent_recorder(str(session_id))
        await redis.delete(f"recorder:steps:{session_id}")
        await redis.setex(f"recorder:active:{session_id}", 3600, "0")
    else:
        await redis.setex(f"recorder:steps:{session_id}", 3600, json.dumps(merged))
    return merged


class SuggestEdgeCasesRequest(BaseModel):
    test_name: str = Field(default="Recorded Test", max_length=255)
    start_url: str = Field(default="https://example.com", max_length=2048)
    steps: list[LowCodeStep] = Field(default_factory=list)


@router.post("/edge-cases/suggest")
async def suggest_edge_cases(
    payload: SuggestEdgeCasesRequest,
    _current_user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    return generate_edge_case_suggestions(
        test_name=payload.test_name.strip() or "Recorded Test",
        start_url=payload.start_url,
        steps=[s.model_dump() for s in payload.steps],
    )


@router.get("/tests", response_model=list[LowCodeTestResponse])
async def list_lowcode_tests(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[LowCodeTestResponse]:
    res = await db.execute(
        select(LowCodeTest)
        .where(LowCodeTest.user_id == current_user.id)
        .order_by(LowCodeTest.created_at.desc())
    )
    return [_serialize_test(t) for t in res.scalars().all()]


@router.post("/tests", response_model=LowCodeTestResponse, status_code=status.HTTP_201_CREATED)
async def create_lowcode_test(
    payload: CreateLowCodeTestRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LowCodeTestResponse:
    url = payload.start_url.strip()
    if not url.startswith(("http://", "https://")):
        url = f"https://{url}"

    steps_list = [s.model_dump() for s in payload.steps]
    test = LowCodeTest(
        user_id=current_user.id,
        project_id=payload.project_id,
        name=payload.name.strip(),
        description=payload.description,
        start_url=url,
        steps_json=json.dumps(steps_list),
        variables_json=json.dumps(payload.variables),
    )
    db.add(test)
    await db.commit()
    await db.refresh(test)

    generated_files: list[str] = []
    if payload.project_id:
        proj = await db.get(PlaywrightProject, payload.project_id)
        if proj and proj.user_id == current_user.id:
            try:
                generated_files = write_recorded_test_files(
                    proj, test.name, test.start_url, steps_list, payload.variables
                )
            except Exception as exc:
                logger.warning("Could not write Playwright files for %s: %s", test.name, exc)

    if payload.source_session_id:
        src = await db.get(BrowserSession, payload.source_session_id)
        if src and src.user_id == current_user.id:
            src.lowcode_test_id = test.id
            if not src.test_name:
                src.test_name = test.name
            await db.commit()

    return _serialize_test(test, generated_files=generated_files)


class AppendStepsRequest(BaseModel):
    steps: list[LowCodeStep] = Field(default_factory=list)
    source_session_id: UUID | None = None
    project_id: UUID | None = None


@router.post("/tests/{test_id}/append-steps", response_model=LowCodeTestResponse)
async def append_steps_to_test(
    test_id: UUID,
    payload: AppendStepsRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LowCodeTestResponse:
    """Appends newly recorded steps onto an existing Low-Code/Playwright test and updates disk files."""
    test = await db.get(LowCodeTest, test_id)
    if test is None or test.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Test not found")

    existing_steps = json.loads(test.steps_json or "[]")
    new_steps = [s.model_dump() for s in payload.steps]
    combined = existing_steps + new_steps
    test.steps_json = json.dumps(combined)
    if not test.project_id and payload.project_id:
        test.project_id = payload.project_id

    if payload.source_session_id:
        src = await db.get(BrowserSession, payload.source_session_id)
        if src and src.user_id == current_user.id:
            src.lowcode_test_id = test.id

    await db.commit()
    await db.refresh(test)

    # Also update live replay cache in Redis if this session has an active replay drawer
    if payload.source_session_id:
        try:
            redis = get_redis()
            raw = await redis.get(f"live_run:{payload.source_session_id}")
            if raw:
                state = json.loads(raw)
                state["steps"] = combined
                state["total_steps"] = len(combined)
                await redis.setex(f"live_run:{payload.source_session_id}", 3600, json.dumps(state))
        except Exception:
            pass

    generated_files: list[str] = []
    if test.project_id:
        proj = await db.get(PlaywrightProject, test.project_id)
        if proj and proj.user_id == current_user.id:
            try:
                generated_files = write_recorded_test_files(
                    proj,
                    test.name,
                    test.start_url,
                    combined,
                    json.loads(test.variables_json or "{}"),
                )
            except Exception as exc:
                logger.warning("Could not update Playwright files for %s: %s", test.name, exc)

    return _serialize_test(test, generated_files=generated_files)


@router.put("/tests/{test_id}", response_model=LowCodeTestResponse)
async def update_lowcode_test(
    test_id: UUID,
    payload: UpdateLowCodeTestRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LowCodeTestResponse:
    test = await db.get(LowCodeTest, test_id)
    if test is None or test.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Test not found")

    if payload.name is not None:
        test.name = payload.name.strip()
    if payload.description is not None:
        test.description = payload.description
    if payload.start_url is not None:
        test.start_url = payload.start_url.strip()
    if payload.steps is not None:
        test.steps_json = json.dumps([s.model_dump() for s in payload.steps])
    if payload.variables is not None:
        test.variables_json = json.dumps(payload.variables)

    await db.commit()
    await db.refresh(test)
    return _serialize_test(test)


@router.delete("/tests/{test_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_lowcode_test(
    test_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    test = await db.get(LowCodeTest, test_id)
    if test is None or test.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Test not found")
    await db.delete(test)
    await db.commit()


@router.get("/tests/{test_id}/export-playwright")
async def export_playwright(
    test_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    test = await db.get(LowCodeTest, test_id)
    if test is None or test.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Test not found")

    code = export_to_playwright_ts(
        name=test.name,
        start_url=test.start_url,
        steps=json.loads(test.steps_json or "[]"),
        variables=json.loads(test.variables_json or "{}"),
    )
    return {"code": code}


@router.get("/tests/{test_id}/runs", response_model=list[LowCodeRunResponse])
async def list_test_runs(
    test_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[LowCodeRunResponse]:
    test = await db.get(LowCodeTest, test_id)
    if test is None or test.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Test not found")
    res = await db.execute(
        select(LowCodeRun)
        .where(LowCodeRun.test_id == test_id, LowCodeRun.user_id == current_user.id)
        .order_by(LowCodeRun.created_at.desc())
        .limit(30)
    )
    return [_serialize_run(r) for r in res.scalars().all()]


@router.get("/runs/{run_id}/report.html", response_class=HTMLResponse)
async def download_html_report(
    run_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    run = await db.get(LowCodeRun, run_id)
    if run is None or run.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run report not found")
    test = await db.get(LowCodeTest, run.test_id)
    if test is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Test not found")

    report = json.loads(run.report_json or "{}")
    pw_code = export_to_playwright_ts(
        test.name,
        test.start_url,
        json.loads(test.steps_json or "[]"),
        json.loads(test.variables_json or "{}"),
    )
    html_str = render_html_report(
        test_name=test.name,
        start_url=test.start_url,
        browser_name=run.browser_name,
        status=run.status,
        duration_ms=run.duration_ms,
        created_at=run.created_at.isoformat(),
        step_results=report.get("step_results", []),
        console_errors=report.get("console_errors", []),
        playwright_code=pw_code,
    )
    return HTMLResponse(
        content=html_str,
        headers={"Content-Disposition": f'attachment; filename="report_{str(run.id)[:8]}.html"'},
    )


@router.post("/tests/{test_id}/run", response_model=LowCodeRunResponse)
async def run_lowcode_test(
    test_id: UUID,
    payload: RunLowCodeRequest = RunLowCodeRequest(),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    orch: DockerOrchestrator = Depends(get_orchestrator),
) -> LowCodeRunResponse:
    test = await db.get(LowCodeTest, test_id)
    if test is None or test.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Test not found")

    b_res = await db.execute(
        select(BrowserImage).where(
            BrowserImage.name == payload.browser_name.lower(), BrowserImage.is_active.is_(True)
        )
    )
    browser = b_res.scalar_one_or_none()
    if browser is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Browser '{payload.browser_name}' not available (use chrome or edge)",
        )

    steps = json.loads(test.steps_json or "[]")
    variables = {**json.loads(test.variables_json or "{}"), **payload.variables_override}
    run_started = time.monotonic()

    sess = BrowserSession(
        user_id=current_user.id,
        browser_image_id=browser.id,
        status="starting",
        start_url=test.start_url,
        width=payload.width,
        height=payload.height,
        test_name=f"[Playwright] {test.name}",
        lowcode_test_id=test.id,
    )
    db.add(sess)
    await db.commit()
    await db.refresh(sess)

    container_id: str | None = None
    try:
        info = await orch.start_session_container(
            session_id=str(sess.id),
            docker_image=browser.docker_image,
            start_url=test.start_url,
            width=payload.width,
            height=payload.height,
        )
        container_id = info.container_id
        sess.container_id = info.container_id
        sess.container_name = info.container_name
        sess.container_ip = info.container_ip
        sess.ws_port = info.ws_port
        sess.cdp_port = info.cdp_port
        sess.status = "running"

        try:
            await orch.start_recording(info.container_id)
            sess.is_recording = True
        except Exception as rec_err:
            logger.warning("Low-code auto-recording skipped: %s", rec_err)

        await db.commit()

        all_passed, step_results, console_errors = await execute_steps_via_cdp(
            container_ip=info.container_ip,
            cdp_port=info.cdp_port,
            start_url=test.start_url,
            steps=steps,
            variables=variables,
        )

        # Save final / failure screenshot & MP4 video
        storage_dir = Path(settings.artifact_storage_dir) / str(sess.id)
        storage_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")

        try:
            png = await orch.capture_screenshot(info.container_id)
            prefix = "failure" if not all_passed else "final"
            shot_name = f"playwright_{prefix}_{ts}.png"
            shot_path = storage_dir / shot_name
            shot_path.write_bytes(png)
            db.add(
                Artifact(
                    session_id=sess.id,
                    artifact_type="screenshot",
                    file_name=shot_name,
                    file_path=str(shot_path),
                )
            )
        except Exception:
            pass

        if sess.is_recording:
            try:
                mp4 = await orch.stop_recording(info.container_id)
                vid_name = f"playwright_run_{ts}.mp4"
                vid_path = storage_dir / vid_name
                vid_path.write_bytes(mp4)
                db.add(
                    Artifact(
                        session_id=sess.id,
                        artifact_type="video",
                        file_name=vid_name,
                        file_path=str(vid_path),
                    )
                )
            except Exception:
                pass

        run_status = "passed" if all_passed else "failed"
        duration_ms = int((time.monotonic() - run_started) * 1000)
        passed_steps = sum(1 for r in step_results if r["status"] == "passed")
        failed_steps = sum(1 for r in step_results if r["status"] == "failed")

        summary_lines = [
            f"Step {r['step']} [{r['status'].upper()}] ({r.get('duration_ms', 0)}ms): {r['description']}"
            + (f" (Self-healed: {r['healed_selector']})" if r.get("healed_selector") else "")
            + (f" — {r['error']}" if r.get("error") else "")
            for r in step_results
        ]
        sess.test_status = run_status
        sess.notes = "\n".join(summary_lines)
        sess.status = "stopped"
        sess.is_recording = False
        sess.ended_at = datetime.now(timezone.utc)

        test.last_status = run_status
        test.last_session_id = sess.id
        test.last_run_at = datetime.now(timezone.utc)

        run_record = LowCodeRun(
            test_id=test.id,
            user_id=current_user.id,
            session_id=sess.id,
            browser_name=browser.name,
            status=run_status,
            total_steps=len(steps),
            passed_steps=passed_steps,
            failed_steps=failed_steps,
            duration_ms=duration_ms,
            report_json=json.dumps(
                {"step_results": step_results, "console_errors": console_errors}
            ),
        )
        db.add(run_record)
        await db.commit()
        await db.refresh(run_record)

        return _serialize_run(run_record)
    except Exception as exc:
        sess.status = "failed"
        sess.test_status = "failed"
        sess.notes = f"Execution error: {exc}"
        sess.ended_at = datetime.now(timezone.utc)
        test.last_status = "failed"
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Playwright test run failed: {exc}",
        ) from exc
    finally:
        if container_id:
            await orch.stop_session_container(container_id)


async def _background_live_replay(
    test_id: UUID,
    user_id: UUID,
    session_id: UUID,
    container_id: str,
    container_ip: str,
    cdp_port: int,
    browser_name: str,
    start_url: str,
    steps: list[dict[str, Any]],
    variables: dict[str, str],
) -> None:
    redis = get_redis()
    orch = get_orchestrator()
    key = f"live_run:{session_id}"
    run_started = time.monotonic()

    async def publish(status_str: str, current_step: int, results: list[dict[str, Any]], errs: list[str], run_id: str | None = None) -> None:
        await redis.setex(
            key,
            1800,
            json.dumps(
                {
                    "status": status_str,
                    "current_step": current_step,
                    "total_steps": len(steps),
                    "steps": steps,
                    "step_results": results,
                    "console_errors": errs,
                    "run_id": run_id,
                }
            ),
        )

    await publish("starting", 0, [], [])
    # Give the frontend noVNC canvas ~2.5s to connect so the user watches from step 1
    await asyncio.sleep(2.5)

    try:
        async def on_progress(cur: int, res_list: list[dict[str, Any]], errs: list[str]) -> None:
            await publish("running", cur, res_list, errs)

        all_passed, step_results, console_errors = await execute_steps_via_cdp(
            container_ip=container_ip,
            cdp_port=cdp_port,
            start_url=start_url,
            steps=steps,
            variables=variables,
            on_progress=on_progress,
        )

        run_status = "passed" if all_passed else "failed"
        duration_ms = int((time.monotonic() - run_started) * 1000)
        passed_steps = sum(1 for r in step_results if r["status"] == "passed")
        failed_steps = sum(1 for r in step_results if r["status"] == "failed")

        storage_dir = Path(settings.artifact_storage_dir) / str(session_id)
        storage_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")

        async with AsyncSessionLocal() as db:
            try:
                png = await orch.capture_screenshot(container_id)
                prefix = "failure" if not all_passed else "final"
                shot_name = f"live_replay_{prefix}_{ts}.png"
                shot_path = storage_dir / shot_name
                shot_path.write_bytes(png)
                db.add(
                    Artifact(
                        session_id=session_id,
                        artifact_type="screenshot",
                        file_name=shot_name,
                        file_path=str(shot_path),
                    )
                )
            except Exception:
                pass

            sess = await db.get(BrowserSession, session_id)
            if sess:
                summary_lines = [
                    f"Step {r['step']} [{r['status'].upper()}] ({r.get('duration_ms', 0)}ms): {r['description']}"
                    + (f" — {r['error']}" if r.get("error") else "")
                    for r in step_results
                ]
                sess.test_status = run_status
                sess.notes = "\n".join(summary_lines)

            test_obj = await db.get(LowCodeTest, test_id)
            if test_obj:
                test_obj.last_status = run_status
                test_obj.last_session_id = session_id
                test_obj.last_run_at = datetime.now(timezone.utc)

            run_record = LowCodeRun(
                test_id=test_id,
                user_id=user_id,
                session_id=session_id,
                browser_name=browser_name,
                status=run_status,
                total_steps=len(steps),
                passed_steps=passed_steps,
                failed_steps=failed_steps,
                duration_ms=duration_ms,
                report_json=json.dumps(
                    {"step_results": step_results, "console_errors": console_errors}
                ),
            )
            db.add(run_record)
            await db.commit()
            await db.refresh(run_record)
            await publish(run_status, len(steps), step_results, console_errors, str(run_record.id))
    except Exception as exc:
        logger.exception("Live replay failed for session %s: %s", session_id, exc)
        await publish("failed", 0, [{"step": 1, "description": "Live replay error", "action": "error", "status": "failed", "error": str(exc)}], [str(exc)])


@router.post("/tests/{test_id}/run-live", response_model=SessionResponse)
async def run_lowcode_test_live(
    test_id: UUID,
    payload: RunLowCodeRequest = RunLowCodeRequest(),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    orch: DockerOrchestrator = Depends(get_orchestrator),
) -> SessionResponse:
    """Starts a visible live browser session and replays the recorded steps live so the user can watch."""
    test = await db.get(LowCodeTest, test_id)
    if test is None or test.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Test not found")

    b_res = await db.execute(
        select(BrowserImage).where(
            BrowserImage.name == payload.browser_name.lower(), BrowserImage.is_active.is_(True)
        )
    )
    browser = b_res.scalar_one_or_none()
    if browser is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Browser '{payload.browser_name}' not available (use chrome or edge)",
        )

    steps = json.loads(test.steps_json or "[]")
    variables = {**json.loads(test.variables_json or "{}"), **payload.variables_override}

    sess = BrowserSession(
        user_id=current_user.id,
        browser_image_id=browser.id,
        status="starting",
        start_url=test.start_url,
        width=payload.width,
        height=payload.height,
        test_name=f"[Live Replay] {test.name}",
        lowcode_test_id=test.id,
    )
    db.add(sess)
    await db.commit()
    await db.refresh(sess)

    info = await orch.start_session_container(
        session_id=str(sess.id),
        docker_image=browser.docker_image,
        start_url=test.start_url,
        width=payload.width,
        height=payload.height,
    )
    sess.container_id = info.container_id
    sess.container_name = info.container_name
    sess.container_ip = info.container_ip
    sess.ws_port = info.ws_port
    sess.cdp_port = info.cdp_port
    sess.status = "running"

    try:
        await orch.start_recording(info.container_id)
        sess.is_recording = True
    except Exception:
        pass

    await db.commit()

    redis = get_redis()
    await redis.setex(f"session:heartbeat:{sess.id}", settings.session_idle_timeout_seconds, "1")
    ws_token = secrets.token_urlsafe(32)
    await redis.setex(f"ws:token:{ws_token}", 300, str(sess.id))

    asyncio.create_task(
        _background_live_replay(
            test_id=test.id,
            user_id=current_user.id,
            session_id=sess.id,
            container_id=info.container_id,
            container_ip=info.container_ip,
            cdp_port=info.cdp_port,
            browser_name=browser.name,
            start_url=test.start_url,
            steps=steps,
            variables=variables,
        )
    )

    return SessionResponse(
        id=sess.id,
        browser_image_id=sess.browser_image_id,
        browser_name=browser.name,
        browser_display_name=browser.display_name,
        browser_version=browser.version,
        status=sess.status,
        start_url=sess.start_url,
        width=sess.width,
        height=sess.height,
        is_recording=sess.is_recording,
        test_name=sess.test_name,
        test_status=sess.test_status,
        lowcode_test_id=sess.lowcode_test_id,
        stream_protocol=settings.stream_protocol,
        started_at=sess.started_at,
        ws_token=ws_token,
    )


@router.post("/sessions/{session_id}/replay-again")
async def replay_test_in_existing_session(
    session_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Re-executes the linked Low-Code/Playwright test inside the currently open live browser session."""
    sess = await db.get(BrowserSession, session_id)
    if (
        sess is None
        or sess.user_id != current_user.id
        or sess.status != "running"
        or not sess.container_id
        or not sess.container_ip
        or not sess.lowcode_test_id
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Active live replay session with a linked test is required",
        )

    test = await db.get(LowCodeTest, sess.lowcode_test_id)
    if test is None or test.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Linked test not found")

    browser = await db.get(BrowserImage, sess.browser_image_id)
    browser_name = browser.name if browser else "chrome"
    steps = json.loads(test.steps_json or "[]")
    variables = json.loads(test.variables_json or "{}")

    asyncio.create_task(
        _background_live_replay(
            test_id=test.id,
            user_id=current_user.id,
            session_id=sess.id,
            container_id=sess.container_id,
            container_ip=sess.container_ip,
            cdp_port=sess.cdp_port,
            browser_name=browser_name,
            start_url=test.start_url,
            steps=steps,
            variables=variables,
        )
    )
    return {"status": "replaying"}


@router.get("/sessions/{session_id}/live-status")
async def get_live_replay_status(
    session_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    sess = await db.get(BrowserSession, session_id)
    if sess is None or sess.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    redis = get_redis()
    raw = await redis.get(f"live_run:{session_id}")
    if not raw:
        return {"status": "idle", "current_step": 0, "total_steps": 0, "steps": [], "step_results": []}
    return json.loads(raw)
