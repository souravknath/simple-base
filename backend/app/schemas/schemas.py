from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field


class AuthRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)


class UserResponse(BaseModel):
    id: UUID
    email: EmailStr
    max_concurrent_sessions: int
    totp_enabled: bool = False
    created_at: datetime

    model_config = {"from_attributes": True}


class TokenResponse(BaseModel):
    access_token: str | None = None
    token_type: str = "bearer"
    user: UserResponse | None = None
    requires_2fa: bool = False
    temp_token: str | None = None


class Verify2FALoginRequest(BaseModel):
    temp_token: str
    code: str = Field(min_length=6, max_length=8)


class TOTPCodeRequest(BaseModel):
    code: str = Field(min_length=6, max_length=8)


class TOTPSetupResponse(BaseModel):
    secret: str
    otpauth_uri: str


class OTPRequest(BaseModel):
    email: EmailStr


class OTPRequestResponse(BaseModel):
    message: str
    expires_in_seconds: int = 300
    dev_code: str | None = None


class OTPVerifyRequest(BaseModel):
    email: EmailStr
    code: str = Field(min_length=6, max_length=6)


class AuthProvidersResponse(BaseModel):
    password: bool = True
    email_otp: bool = True
    google: bool = False
    github: bool = False
    microsoft: bool = False
    enterprise_sso: bool = False


class BrowserImageResponse(BaseModel):
    id: UUID
    name: str
    display_name: str
    version: str
    docker_image: str
    is_active: bool

    model_config = {"from_attributes": True}


class CreateSessionRequest(BaseModel):
    browser_image_id: UUID
    start_url: str = Field(default="https://example.com", max_length=2048)
    width: int = Field(default=1280, ge=320, le=3840)
    height: int = Field(default=800, ge=320, le=2160)
    device_name: str | None = Field(default=None, max_length=128)
    user_agent: str | None = Field(default=None, max_length=512)
    test_name: str | None = Field(default=None, max_length=255)
    auto_record: bool = False


class ResizeSessionRequest(BaseModel):
    width: int = Field(ge=320, le=3840)
    height: int = Field(ge=320, le=2160)


class ReviewSessionRequest(BaseModel):
    test_name: str | None = Field(default=None, max_length=255)
    test_status: Literal["unmarked", "passed", "failed"] | None = None
    notes: str | None = Field(default=None, max_length=4000)


class ArtifactResponse(BaseModel):
    id: UUID
    session_id: UUID
    artifact_type: str
    file_name: str
    created_at: datetime

    model_config = {"from_attributes": True}


class SessionResponse(BaseModel):
    id: UUID
    browser_image_id: UUID
    browser_name: str | None = None
    browser_display_name: str | None = None
    browser_version: str | None = None
    status: str
    start_url: str
    width: int
    height: int
    device_name: str | None = None
    user_agent: str | None = None
    is_recording: bool = False
    test_name: str | None = None
    test_status: str = "unmarked"
    notes: str | None = None
    lowcode_test_id: UUID | None = None
    artifact_count: int = 0
    stream_protocol: str = "novnc"
    started_at: datetime
    ended_at: datetime | None = None
    ws_token: str | None = None

    model_config = {"from_attributes": True}


class TestStatsResponse(BaseModel):
    total_tests: int
    running_tests: int
    passed_tests: int
    failed_tests: int
    total_screenshots: int
    total_videos: int


class TunnelInfoResponse(BaseModel):
    tunnel_id: str
    name: str
    container_url: str
    connected_at: datetime
