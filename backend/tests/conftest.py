"""Tests run against TEST_DATABASE_URL (eventpass_test) with a fresh schema per run."""
import os
import uuid

import app.core.config as config

# Point the app at the test database before the engine is created.
os.environ["DATABASE_URL"] = config.settings.test_database_url
config.get_settings.cache_clear()
config.settings = config.get_settings()

from datetime import UTC, datetime, timedelta  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.permissions import sync_default_permissions  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base, Event, Interest, OrganizerProfile, Room, Session, User  # noqa: E402
from app.models.enums import ApprovalStatus, EventStatus, Role  # noqa: E402

assert "test" in str(engine.url.database), "Refusing to run tests against a non-test database"


@pytest.fixture(scope="session", autouse=True)
def schema():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        sync_default_permissions(db, only_missing_keys=False)
        db.commit()
    yield
    Base.metadata.drop_all(engine)


@pytest.fixture()
def client():
    return TestClient(app)


@pytest.fixture()
def db():
    with SessionLocal() as s:
        yield s


def _uid() -> str:
    return uuid.uuid4().hex[:8]


def make_user(db, role: Role, *, approved: bool = True) -> User:
    n = _uid()
    user = User(name=f"{role.value} {n}", email=f"{role.value}{n}@test.dev", password_hash=hash_password("pw123456"),
                role=role, email_verified=True)
    db.add(user)
    db.flush()
    if role == Role.ORGANIZER:
        db.add(OrganizerProfile(user_id=user.id, organization_name="Org", contact_email=user.email,
                                status=ApprovalStatus.APPROVED if approved else ApprovalStatus.PENDING))
    db.commit()
    return user


def auth(user: User) -> dict:
    return {"X-User-Id": str(user.id)}


def admin_approval(db) -> dict:
    """Event fields for a published event an administrator approved (attendees only see those)."""
    admin = make_user(db, Role.ADMIN)
    return {"status": EventStatus.PUBLISHED, "approved_by_id": admin.id, "approved_at": datetime.now(UTC)}


@pytest.fixture()
def published_event(db):
    """An approved organizer's published event with 3 tagged sessions."""
    org = make_user(db, Role.ORGANIZER)
    tag = {n: Interest(name=f"{n} {_uid()}", group_name=g) for n, g in
           [("AI", "Technology"), ("ML", "Technology"), ("Robotics", "Technology"), ("Health", "Science")]}
    db.add_all(tag.values())
    start = (datetime.now(UTC) + timedelta(days=10)).replace(hour=4, minute=0, second=0, microsecond=0)
    event = Event(organizer_id=org.id, title="Test Fest", starts_at=start, ends_at=start + timedelta(days=2),
                  **admin_approval(db))
    db.add(event)
    db.flush()
    room = Room(event_id=event.id, name="Hall", capacity=2)
    sessions = [
        Session(event=event, room=room, title="AI and ML", session_type="Talk", category="Technology",
                starts_at=start, ends_at=start + timedelta(hours=1), capacity=2, tags=[tag["AI"], tag["ML"]]),
        Session(event=event, room=room, title="Robots", session_type="Workshop", category="Technology",
                starts_at=start + timedelta(hours=2), ends_at=start + timedelta(hours=3), capacity=2,
                tags=[tag["Robotics"]], is_featured=True),
        Session(event=event, room=room, title="Health only", session_type="Talk", category="Science",
                starts_at=start + timedelta(days=1), ends_at=start + timedelta(days=1, hours=1), capacity=2,
                tags=[tag["Health"]]),
    ]
    db.add_all(sessions)
    db.commit()
    return {"organizer": org, "event": event, "sessions": sessions, "tags": tag}
