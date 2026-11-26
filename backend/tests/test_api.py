import os
from pathlib import Path
from unittest.mock import AsyncMock

import pyotp
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

# Point settings to in-memory SQLite before importing app modules
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["ARTIFACT_STORAGE_DIR"] = str(Path(__file__).parent / ".tmp_artifacts")

from app.core import database  # noqa: E402
from app.main import app  # noqa: E402
from app.models.models import BrowserImage  # noqa: E402
from app.services.orchestrator import ContainerInfo, get_orchestrator  # noqa: E402


class FakeRedis:
    def __init__(self) -> None:
        self.store: dict[str, str] = {}

    async def setex(self, key: str, _ttl: int, value: str) -> None:
        self.store[key] = value

    async def get(self, key: str) -> str | None:
        return self.store.get(key)

    async def delete(self, key: str) -> None:
        self.store.pop(key, None)

    async def exists(self, key: str) -> int:
        return 1 if key in self.store else 0


@pytest_asyncio.fixture
async def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(database.Base.metadata.create_all)

    async with session_factory() as db:
        db.add_all(
            [
                BrowserImage(
                    name="chrome",
                    display_name="Google Chrome",
                    version="latest",
                    docker_image="browserstack-chrome:latest",
                    is_active=True,
                ),
                BrowserImage(
                    name="edge",
                    display_name="Microsoft Edge",
                    version="latest",
                    docker_image="browserstack-edge:latest",
                    is_active=True,
                ),
            ]
        )
        await db.commit()

    fake_redis = FakeRedis()
    monkeypatch.setattr("app.api.auth.get_redis", lambda: fake_redis)
    monkeypatch.setattr("app.api.sessions.get_redis", lambda: fake_redis)
    monkeypatch.setattr("app.api.ws.get_redis", lambda: fake_redis)
    monkeypatch.setattr("app.api.grid.get_redis", lambda: fake_redis)
    monkeypatch.setattr("app.api.sessions.settings.artifact_storage_dir", str(tmp_path))

    mock_orch = AsyncMock()
    mock_orch.start_session_container.return_value = ContainerInfo(
        container_id="mock-container-123",
        container_name="bs-session-mock",
        container_ip="172.20.0.5",
        ws_port=6080,
        cdp_port=9222,
    )
    mock_orch.capture_screenshot.return_value = b"\x89PNG\r\n\x1a\nMOCKPNG"
    mock_orch.stop_recording.return_value = b"\x00\x00\x00\x18ftypmp42MOCKMP4"

    async def override_get_db():
        async with session_factory() as db:
            yield db

    app.dependency_overrides[database.get_db] = override_get_db
    app.dependency_overrides[get_orchestrator] = lambda: mock_orch

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac, mock_orch

    app.dependency_overrides.clear()
    await engine.dispose()


@pytest.mark.asyncio
async def test_full_session_lifecycle_with_recording_review_and_2fa(client):
    ac, mock_orch = client

    # 1. Register user
    reg = await ac.post(
        "/api/auth/register",
        json={"email": "dev@example.com", "password": "supersecretpassword"},
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 2. Setup and enable TOTP 2FA
    setup_2fa = await ac.post("/api/auth/2fa/setup", headers=headers)
    assert setup_2fa.status_code == 200
    secret = setup_2fa.json()["secret"]
    code = pyotp.TOTP(secret).now()

    en_2fa = await ac.post("/api/auth/2fa/enable", headers=headers, json={"code": code})
    assert en_2fa.status_code == 200
    assert en_2fa.json()["totp_enabled"] is True

    # 3. Verify 2FA login flow
    login_step1 = await ac.post(
        "/api/auth/login",
        json={"email": "dev@example.com", "password": "supersecretpassword"},
    )
    assert login_step1.status_code == 200
    assert login_step1.json()["requires_2fa"] is True
    temp_token = login_step1.json()["temp_token"]

    login_step2 = await ac.post(
        "/api/auth/verify-2fa",
        json={"temp_token": temp_token, "code": pyotp.TOTP(secret).now()},
    )
    assert login_step2.status_code == 200
    assert login_step2.json()["access_token"]

    # 4. Launch session with auto_record=True & device preset
    browsers = (await ac.get("/api/browsers", headers=headers)).json()
    browser_id = browsers[0]["id"]

    launch = await ac.post(
        "/api/sessions",
        headers=headers,
        json={
            "browser_image_id": browser_id,
            "start_url": "example.com",
            "width": 390,
            "height": 844,
            "device_name": "iPhone 15 Pro",
            "test_name": "Homepage Smoke Test",
            "auto_record": True,
        },
    )
    assert launch.status_code == 201
    sess = launch.json()
    assert sess["is_recording"] is True
    session_id = sess["id"]

    # 5. Mark test passed + add notes
    review = await ac.patch(
        f"/api/sessions/{session_id}/review",
        headers=headers,
        json={"test_status": "passed", "notes": "All cards rendered properly"},
    )
    assert review.status_code == 200
    assert review.json()["test_status"] == "passed"

    # 6. Capture screenshot
    shot = await ac.post(f"/api/sessions/{session_id}/screenshot", headers=headers)
    assert shot.status_code == 201

    # 7. Stop session -> auto-finalizes recording into video artifact!
    stop = await ac.delete(f"/api/sessions/{session_id}", headers=headers)
    assert stop.status_code == 204
    mock_orch.stop_recording.assert_awaited_once_with("mock-container-123")
    mock_orch.stop_session_container.assert_awaited_once_with("mock-container-123")

    # 8. Verify Test Stats KPI endpoint
    stats = await ac.get("/api/sessions/stats", headers=headers)
    assert stats.status_code == 200
    s_data = stats.json()
    assert s_data["total_tests"] == 1
    assert s_data["passed_tests"] == 1
    assert s_data["total_screenshots"] == 1
    assert s_data["total_videos"] == 1
