from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    max_concurrent_sessions: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    totp_secret: Mapped[str | None] = mapped_column(String(64), nullable=True)
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    sessions: Mapped[list["BrowserSession"]] = relationship(back_populates="user")


class BrowserImage(Base):
    __tablename__ = "browser_images"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(128), nullable=False)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    docker_image: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class BrowserSession(Base):
    __tablename__ = "sessions"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("users.id"), index=True, nullable=False)
    browser_image_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("browser_images.id"), nullable=False
    )
    container_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    container_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    container_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ws_port: Mapped[int] = mapped_column(Integer, default=6080, nullable=False)
    cdp_port: Mapped[int] = mapped_column(Integer, default=9222, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="starting", index=True, nullable=False)
    start_url: Mapped[str] = mapped_column(String(2048), default="https://example.com", nullable=False)
    width: Mapped[int] = mapped_column(Integer, default=1280, nullable=False)
    height: Mapped[int] = mapped_column(Integer, default=800, nullable=False)
    device_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)
    is_recording: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    test_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    test_status: Mapped[str] = mapped_column(String(32), default="unmarked", nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    lowcode_test_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped["User"] = relationship(back_populates="sessions")
    browser_image: Mapped["BrowserImage"] = relationship()
    artifacts: Mapped[list["Artifact"]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )


class Artifact(Base):
    __tablename__ = "artifacts"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("sessions.id"), index=True, nullable=False
    )
    artifact_type: Mapped[str] = mapped_column(String(32), nullable=False)  # screenshot | video
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    session: Mapped["BrowserSession"] = relationship(back_populates="artifacts")


class VisualBaseline(Base):
    __tablename__ = "visual_baselines"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("users.id"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    url: Mapped[str] = mapped_column(String(2048), nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    artifact_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("artifacts.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AccessibilityReport(Base):
    __tablename__ = "accessibility_reports"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("sessions.id"), index=True, nullable=False
    )
    url: Mapped[str] = mapped_column(String(2048), nullable=False)
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    total_issues: Mapped[int] = mapped_column(Integer, nullable=False)
    issues_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PlaywrightProject(Base):
    __tablename__ = "playwright_projects"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("users.id"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    folder_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    base_url: Mapped[str] = mapped_column(String(2048), default="https://example.com", nullable=False)
    framework: Mapped[str] = mapped_column(String(32), default="playwright", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class LowCodeTest(Base):
    __tablename__ = "lowcode_tests"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("users.id"), index=True, nullable=False)
    project_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("playwright_projects.id", ondelete="SET NULL"), index=True, nullable=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    start_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    steps_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    variables_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    last_status: Mapped[str] = mapped_column(String(32), default="never_run", nullable=False)
    last_session_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class LowCodeRun(Base):
    __tablename__ = "lowcode_runs"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    test_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("lowcode_tests.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("users.id"), index=True, nullable=False)
    session_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    browser_name: Mapped[str] = mapped_column(String(64), default="chrome", nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)  # passed | failed
    total_steps: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    passed_steps: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_steps: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    report_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
