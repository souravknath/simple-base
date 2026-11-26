from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = (
        "postgresql+asyncpg://browserstack:browserstack_dev_pass@postgres:5432/browserstack"
    )
    redis_url: str = "redis://redis:6379/0"

    jwt_secret_key: str = "dev-secret-key-change-in-production-32bytes"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 1440

    docker_browser_network: str = "browserstack_browser_net"
    session_max_duration_seconds: int = 1800
    session_idle_timeout_seconds: int = 180
    default_max_concurrent_sessions: int = 3
    artifact_storage_dir: str = "/app/storage/artifacts"
    playwright_projects_dir: str = "/app/playwright-projects"
    host_projects_root: str = r"c:\Project\browserstack\playwright-projects"
    cors_origins: str = "http://localhost:3000,http://localhost:5173"
    frontend_url: str = "http://localhost:5173"
    backend_public_url: str = "http://localhost:8000"

    # Phase 5: Warm pool & pluggable stream protocol (novnc | webrtc)
    warm_pool_enabled: bool = False
    warm_pool_size: int = 1
    stream_protocol: str = "novnc"

    # Email OTP (passwordless login)
    dev_show_otp: bool = True
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "noreply@browsercloud.local"

    # SSO Providers (OAuth2 / OIDC)
    google_client_id: str = ""
    google_client_secret: str = ""
    github_client_id: str = ""
    github_client_secret: str = ""
    microsoft_client_id: str = ""
    microsoft_client_secret: str = ""
    oidc_authorize_url: str = ""
    oidc_token_url: str = ""
    oidc_userinfo_url: str = ""
    oidc_client_id: str = ""
    oidc_client_secret: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
