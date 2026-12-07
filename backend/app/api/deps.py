"""Shared request dependencies: database session, current user, permission checks.

Authentication accepts either
  * `Authorization: Bearer <jwt>`  (the React frontend), or
  * `X-User-Id: <id>`              (Postman / Swagger, only when DEV_AUTH_HEADER=true
                                    and not in production).

Authorisation is permission-based (app/core/permissions.py):

    @router.post("/events", dependencies=[Depends(require_permission("events:manage"))])
"""
from collections.abc import Callable
from typing import Annotated

import jwt
from fastapi import Depends, Header, HTTPException, Path, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.permissions import effective_permissions
from app.core.security import ACCESS, decode_token
from app.db.session import get_db
from app.models import OrganizerProfile, User
from app.models.enums import ApprovalStatus, Role

DbSession = Annotated[Session, Depends(get_db)]
bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)] = None,
    x_user_id: Annotated[int | None, Header()] = None,
) -> User:
    user_id: int | None = None
    if credentials:
        try:
            user_id = int(decode_token(credentials.credentials, ACCESS)["sub"])
        except (jwt.PyJWTError, KeyError, ValueError):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token") from None
    elif x_user_id is not None and settings.dev_auth_header and not settings.is_production:
        user_id = x_user_id

    if user_id is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    user = db.get(User, user_id)
    if not user or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User not found or inactive")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def organizer_status(db: Session, user: User) -> str | None:
    if user.role != Role.ORGANIZER:
        return None
    profile = db.get(OrganizerProfile, user.id)
    return profile.status if profile else ApprovalStatus.PENDING


def require_roles(*roles: Role) -> Callable[..., User]:
    """Coarse check by role. Prefer require_permission for actions."""
    def checker(user: CurrentUser) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have access to this resource")
        return user
    return checker


def require_permission(permission: str) -> Callable[..., User]:
    """Allows the request if the user's role holds `permission`. Organizers must
    also be approved by an administrator before any organizer action."""
    def checker(user: CurrentUser, db: DbSession) -> User:
        if permission not in effective_permissions(db, user.role):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Missing permission: {permission}")
        if user.role == Role.ORGANIZER and organizer_status(db, user) != ApprovalStatus.APPROVED:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your organizer account is awaiting administrator approval")
        return user
    return checker


def attendee_in_path(permission: str) -> Callable[..., User]:
    """For /attendees/{attendee_id}/... routes: the caller must be that attendee
    (and hold `permission`) or an administrator. Returns the attendee."""
    def checker(attendee_id: Annotated[int, Path()], user: CurrentUser, db: DbSession) -> User:
        if user.role == Role.ADMIN:
            attendee = db.get(User, attendee_id)
        elif user.id == attendee_id and permission in effective_permissions(db, user.role):
            attendee = user
        else:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You can only access your own attendee data")
        if not attendee or attendee.role != Role.ATTENDEE:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Attendee not found")
        return attendee
    return checker
