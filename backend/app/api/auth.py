import asyncio
import logging
import secrets
import smtplib
from email.message import EmailMessage
from urllib.parse import urlencode

import httpx
import pyotp
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db, get_redis
from app.core.security import (
    create_2fa_temp_token,
    create_access_token,
    decode_token,
    get_current_user,
    hash_password,
    verify_password,
)
from app.models.models import User
from app.schemas.schemas import (
    AuthProvidersResponse,
    AuthRequest,
    OTPRequest,
    OTPRequestResponse,
    OTPVerifyRequest,
    TokenResponse,
    TOTPCodeRequest,
    TOTPSetupResponse,
    UserResponse,
    Verify2FALoginRequest,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth", tags=["auth"])
settings = get_settings()


def _send_email_otp_sync(to_email: str, code: str) -> None:
    msg = EmailMessage()
    msg["Subject"] = f"Your BrowserCloud login code: {code}"
    msg["From"] = settings.smtp_from
    msg["To"] = to_email
    msg.set_content(f"Your one-time BrowserCloud verification code is: {code}\n\nIt expires in 5 minutes.")
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
        smtp.starttls()
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(msg)


async def _get_or_create_passwordless_user(email: str, db: AsyncSession) -> User:
    normalized = email.lower().strip()
    result = await db.execute(select(User).where(User.email == normalized))
    user = result.scalar_one_or_none()
    if user is None:
        user = User(
            email=normalized,
            password_hash=hash_password(secrets.token_urlsafe(32)),
            max_concurrent_sessions=settings.default_max_concurrent_sessions,
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)
    return user


@router.get("/providers", response_model=AuthProvidersResponse)
async def list_auth_providers() -> AuthProvidersResponse:
    return AuthProvidersResponse(
        password=True,
        email_otp=True,
        google=bool(settings.google_client_id and settings.google_client_secret),
        github=bool(settings.github_client_id and settings.github_client_secret),
        microsoft=bool(settings.microsoft_client_id and settings.microsoft_client_secret),
        enterprise_sso=bool(settings.oidc_authorize_url and settings.oidc_client_id),
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(payload: AuthRequest, db: AsyncSession = Depends(get_db)) -> TokenResponse:
    existing = await db.execute(select(User).where(User.email == payload.email.lower()))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
        )

    user = User(
        email=payload.email.lower(),
        password_hash=hash_password(payload.password),
        max_concurrent_sessions=settings.default_max_concurrent_sessions,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    token = create_access_token(user.id)
    return TokenResponse(access_token=token, user=UserResponse.model_validate(user))


@router.post("/login", response_model=TokenResponse)
async def login(payload: AuthRequest, db: AsyncSession = Depends(get_db)) -> TokenResponse:
    result = await db.execute(select(User).where(User.email == payload.email.lower()))
    user = result.scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    if user.totp_enabled and user.totp_secret:
        return TokenResponse(
            requires_2fa=True,
            temp_token=create_2fa_temp_token(user.id),
        )

    token = create_access_token(user.id)
    return TokenResponse(access_token=token, user=UserResponse.model_validate(user))


@router.post("/otp/request", response_model=OTPRequestResponse)
async def request_email_otp(payload: OTPRequest) -> OTPRequestResponse:
    email = payload.email.lower().strip()
    code = f"{secrets.randbelow(1_000_000):06d}"
    redis = get_redis()
    await redis.setex(f"auth:otp:{email}", 300, code)

    if settings.smtp_host:
        try:
            await asyncio.to_thread(_send_email_otp_sync, email, code)
            return OTPRequestResponse(message=f"6-digit login code sent to {email}")
        except Exception as exc:
            logger.warning("SMTP send failed for %s: %s", email, exc)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to send OTP email via SMTP",
            ) from exc

    logger.info("DEV Email OTP for %s: %s", email, code)
    return OTPRequestResponse(
        message="OTP generated (SMTP not configured — shown below in dev mode)",
        dev_code=code if settings.dev_show_otp else None,
    )


@router.post("/otp/verify", response_model=TokenResponse)
async def verify_email_otp(
    payload: OTPVerifyRequest, db: AsyncSession = Depends(get_db)
) -> TokenResponse:
    email = payload.email.lower().strip()
    redis = get_redis()
    stored = await redis.get(f"auth:otp:{email}")
    if not stored or stored != payload.code.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired OTP code",
        )
    await redis.delete(f"auth:otp:{email}")

    user = await _get_or_create_passwordless_user(email, db)
    token = create_access_token(user.id)
    return TokenResponse(access_token=token, user=UserResponse.model_validate(user))


def _get_sso_config(provider: str) -> dict[str, str]:
    redirect_uri = f"{settings.backend_public_url.rstrip('/')}/api/auth/sso/{provider}/callback"
    configs = {
        "google": {
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "authorize_url": "https://accounts.google.com/o/oauth2/v2/auth",
            "token_url": "https://oauth2.googleapis.com/token",
            "userinfo_url": "https://www.googleapis.com/oauth2/v3/userinfo",
            "scope": "openid email profile",
            "redirect_uri": redirect_uri,
        },
        "github": {
            "client_id": settings.github_client_id,
            "client_secret": settings.github_client_secret,
            "authorize_url": "https://github.com/login/oauth/authorize",
            "token_url": "https://github.com/login/oauth/access_token",
            "userinfo_url": "https://api.github.com/user/emails",
            "scope": "user:email",
            "redirect_uri": redirect_uri,
        },
        "microsoft": {
            "client_id": settings.microsoft_client_id,
            "client_secret": settings.microsoft_client_secret,
            "authorize_url": "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
            "token_url": "https://login.microsoftonline.com/common/oauth2/v2.0/token",
            "userinfo_url": "https://graph.microsoft.com/oidc/userinfo",
            "scope": "openid email profile",
            "redirect_uri": redirect_uri,
        },
        "enterprise": {
            "client_id": settings.oidc_client_id,
            "client_secret": settings.oidc_client_secret,
            "authorize_url": settings.oidc_authorize_url,
            "token_url": settings.oidc_token_url,
            "userinfo_url": settings.oidc_userinfo_url,
            "scope": "openid email profile",
            "redirect_uri": redirect_uri,
        },
    }
    cfg = configs.get(provider)
    if not cfg or not cfg["client_id"] or not cfg["authorize_url"]:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail=f"{provider.title()} SSO is not configured yet. Add {provider.upper()}_CLIENT_ID and {provider.upper()}_CLIENT_SECRET to .env.",
        )
    return cfg


@router.get("/sso/{provider}/login")
async def sso_login(provider: str) -> RedirectResponse:
    cfg = _get_sso_config(provider.lower())
    state = secrets.token_urlsafe(24)
    redis = get_redis()
    await redis.setex(f"auth:sso_state:{state}", 300, provider.lower())

    params = {
        "client_id": cfg["client_id"],
        "redirect_uri": cfg["redirect_uri"],
        "response_type": "code",
        "scope": cfg["scope"],
        "state": state,
    }
    return RedirectResponse(f"{cfg['authorize_url']}?{urlencode(params)}")


@router.get("/sso/{provider}/callback")
async def sso_callback(
    provider: str,
    code: str = Query(...),
    state: str = Query(...),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    prov = provider.lower()
    cfg = _get_sso_config(prov)
    redis = get_redis()
    stored_prov = await redis.get(f"auth:sso_state:{state}")
    if stored_prov != prov:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid SSO state")
    await redis.delete(f"auth:sso_state:{state}")

    async with httpx.AsyncClient(timeout=15.0) as client:
        token_resp = await client.post(
            cfg["token_url"],
            data={
                "client_id": cfg["client_id"],
                "client_secret": cfg["client_secret"],
                "code": code,
                "redirect_uri": cfg["redirect_uri"],
                "grant_type": "authorization_code",
            },
            headers={"Accept": "application/json"},
        )
        token_resp.raise_for_status()
        access_tok = token_resp.json().get("access_token")
        if not access_tok:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="SSO token exchange failed")

        info_resp = await client.get(
            cfg["userinfo_url"],
            headers={"Authorization": f"Bearer {access_tok}", "Accept": "application/json"},
        )
        info_resp.raise_for_status()
        info = info_resp.json()

    if prov == "github" and isinstance(info, list):
        primary = next((e for e in info if e.get("primary") and e.get("verified")), info[0] if info else {})
        email = primary.get("email")
    else:
        email = info.get("email") or info.get("preferred_username")

    if not email:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="SSO provider did not return an email")

    user = await _get_or_create_passwordless_user(email, db)
    jwt_token = create_access_token(user.id)
    return RedirectResponse(f"{settings.frontend_url.rstrip('/')}/?sso_token={jwt_token}")


@router.post("/verify-2fa", response_model=TokenResponse)
async def verify_2fa_login(
    payload: Verify2FALoginRequest, db: AsyncSession = Depends(get_db)
) -> TokenResponse:
    user_id = decode_token(payload.temp_token, expected_scope="2fa_pending")
    user = await db.get(User, user_id)
    if user is None or not user.totp_enabled or not user.totp_secret:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="2FA is not enabled for this account",
        )

    totp = pyotp.TOTP(user.totp_secret)
    if not totp.verify(payload.code.strip(), valid_window=1):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid 2FA verification code",
        )

    token = create_access_token(user.id)
    return TokenResponse(access_token=token, user=UserResponse.model_validate(user))


@router.post("/2fa/setup", response_model=TOTPSetupResponse)
async def setup_2fa(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TOTPSetupResponse:
    secret = pyotp.random_base32()
    current_user.totp_secret = secret
    current_user.totp_enabled = False
    await db.commit()

    uri = pyotp.totp.TOTP(secret).provisioning_uri(
        name=current_user.email, issuer_name="BrowserCloud"
    )
    return TOTPSetupResponse(secret=secret, otpauth_uri=uri)


@router.post("/2fa/enable", response_model=UserResponse)
async def enable_2fa(
    payload: TOTPCodeRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserResponse:
    if not current_user.totp_secret:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Call /api/auth/2fa/setup first",
        )
    totp = pyotp.TOTP(current_user.totp_secret)
    if not totp.verify(payload.code.strip(), valid_window=1):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid 6-digit authenticator code",
        )
    current_user.totp_enabled = True
    await db.commit()
    await db.refresh(current_user)
    return UserResponse.model_validate(current_user)


@router.post("/2fa/disable", response_model=UserResponse)
async def disable_2fa(
    payload: TOTPCodeRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserResponse:
    if not current_user.totp_enabled or not current_user.totp_secret:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="2FA is not currently enabled",
        )
    totp = pyotp.TOTP(current_user.totp_secret)
    if not totp.verify(payload.code.strip(), valid_window=1):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid 6-digit authenticator code",
        )
    current_user.totp_enabled = False
    current_user.totp_secret = None
    await db.commit()
    await db.refresh(current_user)
    return UserResponse.model_validate(current_user)


@router.get("/me", response_model=UserResponse)
async def me(current_user: User = Depends(get_current_user)) -> UserResponse:
    return UserResponse.model_validate(current_user)
