"""Shared session queries and the JSON "card" every feature returns for a session.

Used by Feature 1 (recommendations), and meant for reuse by Feature 2
(schedule), 4 (dashboard), 5 (occupancy), 10 (recovery alternatives).
"""
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session as DbSession
from sqlalchemy.orm import selectinload

from app.models import Event, OrganizerProfile, Session, SessionRegistration, User
from app.models.enums import ApprovalStatus, EventStatus, Role, SessionStatus

FEW_SEATS_RATIO = 0.75       # >= 75% registered -> "Few seats left"
ACTIVE_SESSION_STATUSES = (SessionStatus.SCHEDULED, SessionStatus.MOVED)


# ---------- which events attendees may see ----------
# An event is listed only when it is published, an administrator approved it
# (approved_at is set by the admin approve endpoint), and its organizer is an
# active, admin-approved organizer. Every attendee-facing query uses these two
# helpers so the rule lives in one place.
def listed_event_clause():
    """SQL condition on `Event` for events attendees may see."""
    approved_organizer = (
        select(User.id).join(OrganizerProfile, OrganizerProfile.user_id == User.id)
        .where(User.id == Event.organizer_id, User.is_active.is_(True), User.role == Role.ORGANIZER,
               OrganizerProfile.status == ApprovalStatus.APPROVED)
        .exists())
    return and_(Event.status == EventStatus.PUBLISHED, Event.approved_at.is_not(None), approved_organizer)


def is_listed(event: Event) -> bool:
    """Python version of `listed_event_clause` for an already loaded event."""
    organizer = event.organizer
    profile = organizer.organizer_profile if organizer else None
    return (event.status == EventStatus.PUBLISHED and event.approved_at is not None
            and organizer is not None and organizer.is_active and organizer.role == Role.ORGANIZER
            and profile is not None and profile.status == ApprovalStatus.APPROVED)


def session_query():
    """Sessions with everything a card needs, loaded in a fixed number of queries."""
    return select(Session).options(
        selectinload(Session.event).selectinload(Event.organizer).selectinload(User.organizer_profile),
        selectinload(Session.room),
        selectinload(Session.tags), selectinload(Session.speakers),
    )


def bookable_sessions(db: DbSession, event_id: int | None = None) -> list[Session]:
    """Active sessions of listed (admin-approved) events that have not ended yet."""
    now = datetime.now(UTC)
    q = (session_query().join(Session.event)
         .where(listed_event_clause(), Session.status.in_(ACTIVE_SESSION_STATUSES),
                Session.ends_at > now))
    if event_id is not None:
        q = q.where(Session.event_id == event_id)
    return list(db.scalars(q.order_by(Session.starts_at, Session.id)))   # id: stable order for ties


def registered_counts(db: DbSession, session_ids: Iterable[int] | None = None,
                      since: datetime | None = None) -> dict[int, int]:
    q = (select(SessionRegistration.session_id, func.count())
         .where(SessionRegistration.status == "confirmed")
         .group_by(SessionRegistration.session_id))
    if session_ids is not None:
        q = q.where(SessionRegistration.session_id.in_(list(session_ids)))
    if since is not None:
        q = q.where(SessionRegistration.created_at >= since)
    return dict(db.execute(q).all())


def event_registration_stats(db: DbSession, event_ids: Iterable[int] | None = None) -> dict[int, dict]:
    """Per event: confirmed registrations, distinct attendees, sessions and total seats,
    over sessions that are not cancelled (past sessions still count). The one place
    attendee, organizer and admin screens get their registration numbers from."""
    active = Session.status != SessionStatus.CANCELLED
    seats = select(Session.event_id, func.count(), func.coalesce(func.sum(Session.capacity), 0)).where(active)
    regs = (select(Session.event_id, func.count(), func.count(func.distinct(SessionRegistration.attendee_id)))
            .join(SessionRegistration, SessionRegistration.session_id == Session.id)
            .where(active, SessionRegistration.status == "confirmed"))
    if event_ids is not None:
        ids = list(event_ids)
        seats, regs = seats.where(Session.event_id.in_(ids)), regs.where(Session.event_id.in_(ids))
    out: dict[int, dict] = {}
    for event_id, n, cap in db.execute(seats.group_by(Session.event_id)):
        out[event_id] = {"sessions": n, "capacity": int(cap), "registrations": 0, "attendees": 0}
    for event_id, n, people in db.execute(regs.group_by(Session.event_id)):
        out.setdefault(event_id, {"sessions": 0, "capacity": 0})
        out[event_id].update(registrations=n, attendees=people)
    return out


def recent_registration_counts(db: DbSession, days: int = 7) -> dict[int, int]:
    return registered_counts(db, since=datetime.now(UTC) - timedelta(days=days))


# ---------- presentation helpers ----------
def _local(dt: datetime, tz: str) -> datetime:
    return dt.astimezone(ZoneInfo(tz))


def _clock(dt: datetime) -> str:
    return dt.strftime("%I:%M").lstrip("0")


def event_day(s: Session) -> int:
    tz = s.event.timezone
    return (_local(s.starts_at, tz).date() - _local(s.event.starts_at, tz).date()).days + 1


def time_label(s: Session) -> str:
    """'Day 1, 10:00-11:00 AM' / 'Day 2, 11:30 AM-12:30 PM' / 'Day 2-3, starts 10:00 AM'."""
    tz = s.event.timezone
    start, end = _local(s.starts_at, tz), _local(s.ends_at, tz)
    day = event_day(s)
    if end.date() != start.date():
        last = day + (end.date() - start.date()).days
        return f"Day {day}-{last}, starts {_clock(start)} {start:%p}"
    if start.strftime("%p") == end.strftime("%p"):
        return f"Day {day}, {_clock(start)}-{_clock(end)} {end:%p}"
    return f"Day {day}, {_clock(start)} {start:%p}-{_clock(end)} {end:%p}"


def seat_info(capacity: int, registered: int, session_type: str) -> dict:
    left = max(capacity - registered, 0)
    unit = "team slots" if session_type == "Competition" else "seats"
    if left == 0:
        label, text = "Full", "Fully booked"
    elif registered / capacity >= FEW_SEATS_RATIO:
        label, text = "Few seats left", f"Only {left} of {capacity} {unit} left"
    else:
        label, text = "Open", f"{left} of {capacity} {unit} left"
    return {"seats_left": left, "seat_label": label, "seats_text": text}


def date_label(s: Session) -> str:
    """'Mon, 14 Dec 2026' in the event's time zone (never the viewer's browser zone)."""
    d = _local(s.starts_at, s.event.timezone)
    return f"{d:%a}, {d.day} {d:%b %Y}"


def is_live(s: Session) -> bool:
    """Session can still be attended: not cancelled, not over, and its event is listed."""
    return (s.status in ACTIVE_SESSION_STATUSES and s.ends_at > datetime.now(UTC)
            and is_listed(s.event))


def session_card(s: Session, registered: int) -> dict:
    return {
        "session_id": s.id,
        "event_id": s.event_id,
        "event_title": s.event.title,
        "event_status": s.event.status,
        "title": s.title,
        "description": s.description,
        "type": s.session_type,
        "category": s.category,
        "status": s.status,
        "is_live": is_live(s),
        "is_featured": s.is_featured,
        "day": event_day(s),
        "date_label": date_label(s),
        "timezone": s.event.timezone,
        "starts_at": s.starts_at.isoformat(),
        "ends_at": s.ends_at.isoformat(),
        "time_label": time_label(s),
        "room": s.room.name if s.room else None,
        "speakers": [sp.name for sp in s.speakers],
        "registered": registered,
        "capacity": s.capacity,
        **seat_info(s.capacity, registered, s.session_type),
        "tags": [t.name for t in s.tags],
    }
