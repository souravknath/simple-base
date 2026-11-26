import json
import re
import shutil
from datetime import datetime
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.models import PlaywrightProject, User
from app.services.lowcode_engine import export_to_playwright_ts

router = APIRouter(prefix="/api/projects", tags=["projects"])
settings = get_settings()


class CreateProjectRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    folder_name: str | None = Field(default=None, max_length=128)
    base_url: str = Field(default="https://example.com", max_length=2048)


class ProjectResponse(BaseModel):
    id: UUID
    name: str
    slug: str
    folder_path: str
    host_path: str
    base_url: str
    files: list[str]
    created_at: datetime


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", value.strip().lower()).strip("-")
    return slug or "playwright-project"


def _list_project_files(folder: Path) -> list[str]:
    if not folder.exists():
        return []
    files: list[str] = []
    for p in sorted(folder.rglob("*")):
        if p.is_file() and "node_modules" not in p.parts:
            files.append(str(p.relative_to(folder)).replace("\\", "/"))
    return files


def scaffold_playwright_project(folder: Path, project_name: str, base_url: str) -> None:
    (folder / "tests").mkdir(parents=True, exist_ok=True)
    (folder / "pages").mkdir(parents=True, exist_ok=True)
    (folder / "test-data").mkdir(parents=True, exist_ok=True)

    pkg = {
        "name": _slugify(project_name),
        "version": "1.0.0",
        "private": True,
        "scripts": {
            "test": "playwright test",
            "test:headed": "playwright test --headed",
            "report": "playwright show-report",
        },
        "devDependencies": {
            "@playwright/test": "^1.49.0",
            "typescript": "^5.6.3",
        },
    }
    pkg_path = folder / "package.json"
    if not pkg_path.exists():
        pkg_path.write_text(json.dumps(pkg, indent=2) + "\n", encoding="utf-8")

    cfg_path = folder / "playwright.config.ts"
    if not cfg_path.exists():
        cfg_path.write_text(
            f'''import {{ defineConfig }} from "@playwright/test";

export default defineConfig({{
  testDir: "./tests",
  timeout: 60_000,
  retries: 1,
  reporter: [["html", {{ open: "never" }}], ["list"]],
  use: {{
    baseURL: {json.dumps(base_url)},
    ignoreHTTPSErrors: true,
    screenshot: "only-on-failure",
    video: "retain-on-failure",
    trace: "on-first-retry",
  }},
}});
''',
            encoding="utf-8",
        )


def write_recorded_test_files(
    project: PlaywrightProject,
    test_name: str,
    start_url: str,
    steps: list[dict],
    variables: dict[str, str],
) -> list[str]:
    """Automatically writes .spec.ts, .locators.ts, and .data.json into the Playwright project."""
    folder = Path(project.folder_path)
    scaffold_playwright_project(folder, project.name, project.base_url)

    slug = _slugify(test_name)
    spec_code = export_to_playwright_ts(test_name, start_url, steps, variables)
    spec_path = folder / "tests" / f"{slug}.spec.ts"
    spec_path.write_text(spec_code + "\n", encoding="utf-8")

    locators_map = {
        f"step_{idx + 1}_{step.get('action', 'action')}": {
            "description": step.get("description", ""),
            "primary": (step.get("selectors") or [""])[0],
            "fallbacks": (step.get("selectors") or [])[1:],
            "text": step.get("text", ""),
        }
        for idx, step in enumerate(steps)
    }
    locators_path = folder / "pages" / f"{slug}.locators.ts"
    locators_path.write_text(
        f"// Auto-generated locators for {test_name}\n"
        f"export const locators = {json.dumps(locators_map, indent=2)} as const;\n",
        encoding="utf-8",
    )

    data_path = folder / "test-data" / f"{slug}.data.json"
    data_path.write_text(
        json.dumps({"testName": test_name, "startUrl": start_url, "variables": variables}, indent=2)
        + "\n",
        encoding="utf-8",
    )

    return [
        f"tests/{slug}.spec.ts",
        f"pages/{slug}.locators.ts",
        f"test-data/{slug}.data.json",
    ]


def _serialize_project(p: PlaywrightProject) -> ProjectResponse:
    folder = Path(p.folder_path)
    host_path = f"{settings.host_projects_root.rstrip('/\\')}\\{p.slug}"
    return ProjectResponse(
        id=p.id,
        name=p.name,
        slug=p.slug,
        folder_path=p.folder_path,
        host_path=host_path,
        base_url=p.base_url,
        files=_list_project_files(folder),
        created_at=p.created_at,
    )


@router.get("", response_model=list[ProjectResponse])
async def list_projects(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ProjectResponse]:
    res = await db.execute(
        select(PlaywrightProject)
        .where(PlaywrightProject.user_id == current_user.id)
        .order_by(PlaywrightProject.created_at.desc())
    )
    return [_serialize_project(p) for p in res.scalars().all()]


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
async def create_project(
    payload: CreateProjectRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProjectResponse:
    slug = _slugify(payload.folder_name or payload.name)
    root = Path(settings.playwright_projects_dir)
    folder = root / slug

    base_url = payload.base_url.strip()
    if base_url and not base_url.startswith(("http://", "https://")):
        base_url = f"https://{base_url}"

    scaffold_playwright_project(folder, payload.name.strip(), base_url)

    proj = PlaywrightProject(
        user_id=current_user.id,
        name=payload.name.strip(),
        slug=slug,
        folder_path=str(folder),
        base_url=base_url,
    )
    db.add(proj)
    await db.commit()
    await db.refresh(proj)
    return _serialize_project(proj)


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(
    project_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    proj = await db.get(PlaywrightProject, project_id)
    if proj is None or proj.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    shutil.rmtree(Path(proj.folder_path), ignore_errors=True)
    await db.delete(proj)
    await db.commit()
