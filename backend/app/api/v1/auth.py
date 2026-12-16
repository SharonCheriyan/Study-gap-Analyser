import logging
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import AuthenticatedPrincipal, get_current_principal, get_current_user
from app.core.config import get_settings
from app.core.rate_limit import limiter
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    generate_reset_token,
    hash_password,
    hash_reset_token,
    verify_password,
)
from app.db.session import get_db
from app.models.user import PasswordResetToken, RevokedToken, StudentProfile, User
from app.schemas.auth import (
    AuthUserResponse,
    LoginRequest,
    LogoutRequest,
    MessageResponse,
    PasswordResetConfirmRequest,
    PasswordResetRequest,
    PasswordResetRequestResponse,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["Authentication"])


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _issue_token_pair(user_id: uuid.UUID) -> TokenResponse:
    settings = get_settings()
    access_token, _, _ = create_access_token(str(user_id))
    refresh_token, _, _ = create_refresh_token(str(user_id))
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=settings.access_token_expire_minutes * 60,
    )


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit("10/minute")
def register_student(
    request: Request,
    payload: RegisterRequest,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Register a new student account and initialize their isolated profile."""
    existing = db.scalar(select(User).where(User.email == payload.email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
        )

    user = User(
        email=payload.email,
        password_hash=hash_password(payload.password),
        is_active=True,
    )
    profile = StudentProfile(
        user=user,
        full_name=payload.full_name,
        university=payload.university,
        degree_program=payload.degree_program,
        semester_or_year=payload.semester_or_year,
        study_preferences={},
    )
    db.add(user)
    db.add(profile)
    db.commit()
    db.refresh(user)

    return _issue_token_pair(user.id)


@router.post("/login", response_model=TokenResponse)
@limiter.limit("15/minute")
def login_student(
    request: Request,
    payload: LoginRequest,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Authenticate a student with email and password."""
    user = db.scalar(select(User).where(User.email == payload.email))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated",
        )

    return _issue_token_pair(user.id)


@router.post("/refresh", response_model=TokenResponse)
@limiter.limit("20/minute")
def refresh_tokens(
    request: Request,
    payload: RefreshRequest,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Rotate refresh token and issue a new access/refresh token pair."""
    try:
        claims = decode_token(payload.refresh_token, expected_type="refresh")
        user_id = uuid.UUID(str(claims["sub"]))
        jti = str(claims["jti"])
        exp = datetime.fromtimestamp(int(claims["exp"]), tz=timezone.utc)
    except (jwt.PyJWTError, ValueError, KeyError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token",
        )

    if db.scalar(select(RevokedToken.id).where(RevokedToken.jti == jti)) is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token has been revoked",
        )

    user = db.scalar(select(User).where(User.id == user_id))
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is inactive or does not exist",
        )

    # Rotate: revoke the used refresh token so it cannot be replayed
    db.add(RevokedToken(jti=jti, expires_at=exp))
    db.commit()

    return _issue_token_pair(user.id)


@router.post("/logout", response_model=MessageResponse)
def logout_student(
    payload: LogoutRequest | None = None,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Revoke the current access token (and optional refresh token)."""
    access_exp = datetime.fromtimestamp(principal.token_exp, tz=timezone.utc)
    if db.scalar(select(RevokedToken.id).where(RevokedToken.jti == principal.token_jti)) is None:
        db.add(RevokedToken(jti=principal.token_jti, expires_at=access_exp))

    if payload and payload.refresh_token:
        try:
            claims = decode_token(payload.refresh_token, expected_type="refresh")
            refresh_jti = str(claims["jti"])
            refresh_exp = datetime.fromtimestamp(int(claims["exp"]), tz=timezone.utc)
            if db.scalar(select(RevokedToken.id).where(RevokedToken.jti == refresh_jti)) is None:
                db.add(RevokedToken(jti=refresh_jti, expires_at=refresh_exp))
        except jwt.PyJWTError:
            # Do not fail logout if the client passes an already expired refresh token
            pass

    db.commit()
    return MessageResponse(message="Logged out successfully")


@router.post("/password-reset/request", response_model=PasswordResetRequestResponse)
@limiter.limit("5/minute")
def request_password_reset(
    request: Request,
    payload: PasswordResetRequest,
    db: Session = Depends(get_db),
) -> PasswordResetRequestResponse:
    """Create a single-use expiring password reset token without leaking account existence."""
    settings = get_settings()
    user = db.scalar(select(User).where(User.email == payload.email))
    dev_token: str | None = None

    if user is not None and user.is_active:
        raw_token, token_digest = generate_reset_token()
        expires_at = datetime.now(timezone.utc) + timedelta(
            minutes=settings.password_reset_expire_minutes
        )
        db.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=token_digest,
                expires_at=expires_at,
            )
        )
        db.commit()

        if settings.app_env in ("development", "test") and settings.debug:
            dev_token = raw_token
        logger.info("Password reset token generated for user_id=%s", user.id)

    return PasswordResetRequestResponse(
        message="If an account exists for that email, a password reset link has been issued.",
        dev_reset_token=dev_token,
    )


@router.post("/password-reset/confirm", response_model=MessageResponse)
@limiter.limit("10/minute")
def confirm_password_reset(
    request: Request,
    payload: PasswordResetConfirmRequest,
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Validate single-use reset token and update password hash."""
    token_digest = hash_reset_token(payload.token)
    reset_record = db.scalar(
        select(PasswordResetToken).where(PasswordResetToken.token_hash == token_digest)
    )
    now = datetime.now(timezone.utc)

    if (
        reset_record is None
        or reset_record.used_at is not None
        or _as_utc(reset_record.expires_at) < now
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset token",
        )

    user = db.scalar(select(User).where(User.id == reset_record.user_id))
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Account is unavailable for password reset",
        )

    user.password_hash = hash_password(payload.new_password)
    reset_record.used_at = now
    db.commit()

    return MessageResponse(message="Password has been reset successfully")


@router.get("/me", response_model=AuthUserResponse)
def get_me(current_user: User = Depends(get_current_user)) -> User:
    """Return basic account details for the authenticated student."""
    return current_user
