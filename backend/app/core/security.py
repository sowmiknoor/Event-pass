"""Password hashing (bcrypt) and signed JWT tokens.

Every token carries a `purpose` so an email-verification link can never be
used as a login token and vice versa."""
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt

from app.core.config import settings

ACCESS = "access"
VERIFY_EMAIL = "verify_email"


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:
        return False


def create_token(user_id: int, purpose: str, minutes: int, **claims) -> str:
    now = datetime.now(UTC)
    payload = {"sub": str(user_id), "purpose": purpose, "iat": now,
               "exp": now + timedelta(minutes=minutes), **claims}
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def create_access_token(user_id: int, role: str) -> str:
    return create_token(user_id, ACCESS, settings.jwt_expire_minutes, role=role)


def decode_token(token: str, purpose: str) -> dict:
    """Raises jwt.PyJWTError if the token is invalid, expired or for another purpose."""
    payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    if payload.get("purpose") != purpose:
        raise jwt.InvalidTokenError("wrong token purpose")
    return payload
