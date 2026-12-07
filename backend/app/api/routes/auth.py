"""Common workflow 1 - registration, login, email verification."""
import jwt
from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, DbSession, organizer_status
from app.core.config import settings
from app.core.events import DomainEvent, emit
from app.core.permissions import effective_permissions
from app.core.security import (
    VERIFY_EMAIL,
    create_access_token,
    create_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.models import OrganizerProfile, User
from app.models.enums import ApprovalStatus, Role
from app.schemas.auth import AttendeeRegister, LoginRequest, OrganizerRegister, TokenOut, UserOut, VerifyEmailRequest
from app.services import audit
from app.services.email import send_email

router = APIRouter(prefix="/api/auth", tags=["Auth"])
VERIFY_TOKEN_MINUTES = 60 * 24


def user_out(db: Session, user: User) -> UserOut:
    return UserOut(
        id=user.id, name=user.name, email=user.email, phone=user.phone, role=user.role,
        email_verified=user.email_verified, is_active=user.is_active,
        organizer_status=organizer_status(db, user),
        permissions=sorted(effective_permissions(db, user.role)),
    )


def send_verification(user: User) -> str:
    """Emails the verification link and returns it."""
    token = create_token(user.id, VERIFY_EMAIL, VERIFY_TOKEN_MINUTES)
    url = f"{settings.frontend_url}/verify-email?token={token}"
    send_email(user.email, "Verify your EventPass email",
               f"Hi {user.name},\n\nConfirm your email address: {url}\n")
    return url


def _session_response(db: Session, user: User, verification_url: str | None = None) -> TokenOut:
    return TokenOut(access_token=create_access_token(user.id, user.role), user=user_out(db, user),
                    dev_verification_url=None if settings.is_production else verification_url)


def _new_user(db: Session, body: AttendeeRegister, role: Role) -> User:
    email = body.email.lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Email is already registered")
    user = User(name=body.name, email=email, phone=body.phone,
                password_hash=hash_password(body.password), role=role)
    db.add(user)
    db.flush()
    return user


@router.post("/register", response_model=TokenOut, status_code=201)
def register_attendee(body: AttendeeRegister, db: DbSession):
    user = _new_user(db, body, Role.ATTENDEE)
    audit.record(db, user.id, "user.register", "user", user.id, role=user.role)
    db.commit()
    url = send_verification(user)
    emit(DomainEvent.USER_REGISTERED, user_id=user.id, role=user.role)
    return _session_response(db, user, url)


@router.post("/register/organizer", response_model=TokenOut, status_code=201)
def register_organizer(body: OrganizerRegister, db: DbSession):
    """Creates the organizer with a *pending* profile. An administrator must
    approve it before the organizer can create or publish events."""
    user = _new_user(db, body, Role.ORGANIZER)
    db.add(OrganizerProfile(
        user_id=user.id, organization_name=body.organization_name, contact_email=body.contact_email,
        contact_phone=body.contact_phone, website=body.website, description=body.description,
        status=ApprovalStatus.PENDING,
    ))
    audit.record(db, user.id, "organizer.apply", "user", user.id, organization=body.organization_name)
    db.commit()
    url = send_verification(user)
    emit(DomainEvent.USER_REGISTERED, user_id=user.id, role=user.role)
    return _session_response(db, user, url)


@router.post("/login", response_model=TokenOut)
def login(body: LoginRequest, db: DbSession):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account is disabled")
    return _session_response(db, user)


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser, db: DbSession):
    return user_out(db, user)


@router.post("/verify-email/request")
def request_verification(user: CurrentUser):
    if user.email_verified:
        return {"message": "Email already verified"}
    url = send_verification(user)
    return {"message": "Verification email sent",
            "dev_verification_url": None if settings.is_production else url}


@router.post("/verify-email", response_model=UserOut)
def verify_email(body: VerifyEmailRequest, db: DbSession):
    try:
        user_id = int(decode_token(body.token, VERIFY_EMAIL)["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Verification link is invalid or expired") from None
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if not user.email_verified:
        user.email_verified = True
        audit.record(db, user.id, "user.verify_email", "user", user.id)
        db.commit()
    return user_out(db, user)
