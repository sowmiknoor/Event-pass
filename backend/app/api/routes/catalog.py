"""Public event catalog and session registration (common workflow 3).

Ticket categories, SSLCommerz checkout and QR e-tickets will be added here or in
a tickets router. When they are, `ensure_event_access` is the single place to
require a paid ticket before an attendee may register for sessions.
"""
from datetime import UTC, datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSessionT

from app.api.deps import DbSession, attendee_in_path, require_permission
from app.core.events import DomainEvent, emit
from app.models import Announcement, Event, Session, SessionRegistration, User
from app.services.sessions import (
    ACTIVE_SESSION_STATUSES,
    bookable_sessions,
    event_registration_stats,
    is_listed,
    listed_event_clause,
    registered_counts,
    session_card,
    session_query,
)

router = APIRouter(prefix="/api", tags=["Events & Sessions"])

Registrant = Annotated[User, Depends(require_permission("sessions:register"))]


def public_event(db: DbSessionT, event_id: int) -> Event:
    event = db.get(Event, event_id)
    if not event or not is_listed(event):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Event not found")
    return event


def ensure_event_access(db: DbSessionT, attendee: User, event: Event) -> None:
    """Hook for the ticket workflow: later, require a paid ticket for `event`."""
    return None


def event_summary(db: DbSessionT, e: Event) -> dict:
    tz = ZoneInfo(e.timezone)
    start, end = e.starts_at.astimezone(tz), e.ends_at.astimezone(tz)
    days = (end.date() - start.date()).days + 1
    label = (f"{start.day} {start:%b} – {end.day} {end:%b %Y}" if days > 1
             else f"{start:%a}, {start.day} {start:%b %Y}")
    open_sessions = bookable_sessions(db, e.id)
    stats = event_registration_stats(db, [e.id]).get(e.id, {})
    profile = e.organizer.organizer_profile if e.organizer else None
    return {"id": e.id, "title": e.title, "description": e.description, "category": e.category,
            "starts_at": e.starts_at, "ends_at": e.ends_at, "timezone": e.timezone, "days": days,
            "date_label": label,
            "organizer": {"name": profile.organization_name if profile else None,
                          "website": profile.website if profile else None},
            "session_count": len(open_sessions),                  # sessions you can still register for
            "total_sessions": stats.get("sessions", 0),
            "registrations": stats.get("registrations", 0),       # confirmed, all non-cancelled sessions
            "attendees": stats.get("attendees", 0),               # distinct people registered
            "capacity": stats.get("capacity", 0),
            "venue": {"name": e.venue.name, "address": e.venue.address,
                      "latitude": e.venue.latitude, "longitude": e.venue.longitude} if e.venue else None}


@router.get("/events")
def list_events(db: DbSession):
    """Admin-approved (published) events that have not ended yet, soonest first."""
    events = db.scalars(select(Event).where(listed_event_clause(), Event.ends_at > datetime.now(UTC))
                        .order_by(Event.starts_at, Event.id))
    return [event_summary(db, e) for e in events]


@router.get("/events/{event_id}")
def get_event(event_id: int, db: DbSession):
    return event_summary(db, public_event(db, event_id))


@router.get("/events/{event_id}/sessions")
def event_sessions(event_id: int, db: DbSession):
    public_event(db, event_id)
    sessions = bookable_sessions(db, event_id)
    counts = registered_counts(db, [s.id for s in sessions])
    return [session_card(s, counts.get(s.id, 0)) for s in sessions]


@router.get("/events/{event_id}/announcements")
def event_announcements(event_id: int, db: DbSession):
    """Organizer announcements for a listed event, newest first."""
    public_event(db, event_id)
    rows = db.scalars(select(Announcement).where(Announcement.event_id == event_id)
                      .order_by(Announcement.created_at.desc(), Announcement.id.desc()))
    return [{"id": a.id, "title": a.title, "body": a.body, "created_at": a.created_at} for a in rows]


@router.get("/sessions/{session_id:int}")
def get_session(session_id: int, db: DbSession):
    s = db.scalar(session_query().where(Session.id == session_id))
    if not s or not is_listed(s.event):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
    return session_card(s, registered_counts(db, [s.id]).get(s.id, 0))


@router.post("/sessions/{session_id:int}/registrations", status_code=201)
def register_for_session(session_id: int, db: DbSession, user: Registrant):
    # Row lock: concurrent registrations for the same session are serialised,
    # so the capacity check below can never be raced past.
    s = db.scalar(select(Session).where(Session.id == session_id).with_for_update())
    if not s or not is_listed(s.event):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
    if s.status not in ACTIVE_SESSION_STATUSES:
        raise HTTPException(status.HTTP_409_CONFLICT, "This session is not open for registration")
    if s.ends_at <= datetime.now(UTC):
        raise HTTPException(status.HTTP_409_CONFLICT, "This session has already ended")
    ensure_event_access(db, user, s.event)
    reg = db.scalar(select(SessionRegistration).where(SessionRegistration.attendee_id == user.id,
                                                      SessionRegistration.session_id == s.id))
    if reg and reg.status == "confirmed":
        raise HTTPException(status.HTTP_409_CONFLICT, "You are already registered for this session")
    # A person cannot be in two rooms at once (any event): refuse a time clash with another registration.
    clash = db.scalar(select(Session).join(SessionRegistration, SessionRegistration.session_id == Session.id).where(
        SessionRegistration.attendee_id == user.id, SessionRegistration.status == "confirmed",
        Session.id != s.id, Session.status.in_(ACTIVE_SESSION_STATUSES),
        Session.starts_at < s.ends_at, Session.ends_at > s.starts_at))
    if clash:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"You are already registered for “{clash.title}” at that time - cancel it first")
    taken = db.scalar(select(func.count()).select_from(SessionRegistration)
                      .where(SessionRegistration.session_id == s.id, SessionRegistration.status == "confirmed"))
    if taken >= s.capacity:
        raise HTTPException(status.HTTP_409_CONFLICT, "This session is full")
    if reg:            # registering again after cancelling is a new sign-up, dated now
        reg.status, reg.created_at = "confirmed", datetime.now(UTC)
    else:
        db.add(SessionRegistration(attendee_id=user.id, session_id=s.id))
    db.commit()
    emit(DomainEvent.REGISTRATION_CREATED, session_id=s.id, event_id=s.event_id, attendee_id=user.id)
    # Return the fresh card (real count after this registration) so the UI updates at once.
    fresh = db.scalar(session_query().where(Session.id == s.id))
    return {**session_card(fresh, registered_counts(db, [s.id]).get(s.id, 0)), "registration_status": "confirmed"}


@router.delete("/sessions/{session_id:int}/registrations", status_code=204, response_class=Response)
def cancel_registration(session_id: int, db: DbSession, user: Registrant):
    reg = db.scalar(select(SessionRegistration).where(SessionRegistration.attendee_id == user.id,
                                                      SessionRegistration.session_id == session_id,
                                                      SessionRegistration.status == "confirmed"))
    if not reg:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "You are not registered for this session")
    session = db.get(Session, session_id)
    if session.ends_at <= datetime.now(UTC):
        # Keeps attendance history truthful: a finished session's registrations are final.
        raise HTTPException(status.HTTP_409_CONFLICT, "This session has already ended")
    reg.status = "cancelled"
    event_id = session.event_id
    db.commit()
    emit(DomainEvent.REGISTRATION_CANCELLED, session_id=session_id, event_id=event_id, attendee_id=user.id)


@router.get("/attendees/{attendee_id}/registrations")
def my_registrations(db: DbSession, attendee: Annotated[User, Depends(attendee_in_path("sessions:register"))]):
    sessions = list(db.scalars(
        session_query().join(SessionRegistration, SessionRegistration.session_id == Session.id)
        .where(SessionRegistration.attendee_id == attendee.id, SessionRegistration.status == "confirmed")
        .order_by(Session.starts_at)))
    counts = registered_counts(db, [s.id for s in sessions])
    return [session_card(s, counts.get(s.id, 0)) for s in sessions]
