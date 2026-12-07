"""Organizer responsibilities: manage own events, rooms and sessions, publish
events, and create gate staff accounts linked to an event.

Feature 5/6/7/9-12 organizer endpoints will live under the same
/api/organizer prefix (e.g. /api/organizer/events/{id}/occupancy-risk) and
reuse `owned_event` below for the ownership check.
"""
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, EmailStr, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSessionT
from sqlalchemy.orm import selectinload

from app.api.deps import DbSession, require_permission
from app.core.events import DomainEvent, emit
from app.core.security import hash_password
from app.models import Announcement, Event, Interest, Room, Session, Speaker, StaffAssignment, User, Venue
from app.models.enums import EventStatus, Role, SessionStatus
from app.services import audit
from app.services.sessions import event_registration_stats, registered_counts, session_card, session_query

router = APIRouter(prefix="/api/organizer", tags=["Organizer"])

Manager = Annotated[User, Depends(require_permission("events:manage"))]
Publisher = Annotated[User, Depends(require_permission("events:publish"))]
StaffManager = Annotated[User, Depends(require_permission("staff:manage"))]


# ---------- request bodies ----------
def _require_tz(*values: datetime | None) -> None:
    """Dates are compared with stored, time-zone aware ones: a naive date would crash that."""
    if any(v is not None and v.tzinfo is None for v in values):
        raise ValueError("Dates must include a time zone, e.g. 2026-12-20T10:00:00+06:00")


class EventBody(BaseModel):
    title: str = Field(min_length=3, max_length=150)
    description: str | None = None
    category: str | None = Field(default=None, max_length=60)
    starts_at: datetime
    ends_at: datetime
    timezone: str = "Asia/Dhaka"
    venue_name: str | None = Field(default=None, max_length=150)
    venue_address: str | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def check_times(self):
        _require_tz(self.starts_at, self.ends_at)
        if self.ends_at <= self.starts_at:
            raise ValueError("The event must end after it starts")
        if self.starts_at < datetime.now(UTC):
            raise ValueError("The event cannot start in the past")
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(f"Unknown time zone: {self.timezone}") from None
        return self


class EventPatch(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=150)
    description: str | None = None
    category: str | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None

    @model_validator(mode="after")
    def check_times(self):
        _require_tz(self.starts_at, self.ends_at)
        return self


class RoomBody(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    capacity: int = Field(gt=0, le=100_000)
    equipment: list[str] = []


class SessionBody(BaseModel):
    title: str = Field(min_length=3, max_length=160)
    description: str | None = None
    session_type: str = Field(min_length=2, max_length=30)     # Talk, Workshop, Competition, ...
    category: str | None = Field(default=None, max_length=60)  # interest group, e.g. "Technology"
    starts_at: datetime
    ends_at: datetime
    room_id: int | None = None
    capacity: int | None = Field(default=None, gt=0)
    is_featured: bool = False
    interest_ids: list[int] = []
    speaker_names: list[str] = []

    @model_validator(mode="after")
    def check_times(self):
        _require_tz(self.starts_at, self.ends_at)
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be after starts_at")
        return self


class SessionPatch(BaseModel):
    title: str | None = None
    description: str | None = None
    session_type: str | None = None
    category: str | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    room_id: int | None = None
    capacity: int | None = Field(default=None, gt=0)
    is_featured: bool | None = None
    interest_ids: list[int] | None = None
    speaker_names: list[str] | None = None

    @model_validator(mode="after")
    def check_times(self):
        _require_tz(self.starts_at, self.ends_at)
        return self


class AnnouncementBody(BaseModel):
    title: str = Field(min_length=3, max_length=150)
    body: str = Field(min_length=3, max_length=2000)


class StaffBody(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    phone: str | None = None
    password: str = Field(min_length=8, max_length=128)
    duty: str | None = Field(default=None, max_length=60)


# ---------- helpers ----------
LOCKED_STATUSES = {EventStatus.REMOVED: "removed", EventStatus.CANCELLED: "cancelled"}


def owned_event(db: DbSessionT, event_id: int, user: User, *, write: bool = False) -> Event:
    """The event if `user` organizes it (administrators may manage any event).
    Removed or cancelled events can still be viewed, but not changed."""
    event = db.get(Event, event_id)
    if not event or (user.role != Role.ADMIN and event.organizer_id != user.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Event not found")
    if write and event.status in LOCKED_STATUSES and user.role != Role.ADMIN:
        what = LOCKED_STATUSES[event.status]
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            f"This event was {what} by an administrator and can no longer be changed")
    return event


def owned_session(db: DbSessionT, session_id: int, user: User, *, write: bool = False) -> Session:
    s = db.get(Session, session_id)
    if not s:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
    owned_event(db, s.event_id, user, write=write)
    return s


def readiness(db: DbSessionT, e: Event) -> dict:
    """What must be in place before an event can be sent to the administrators."""
    n_rooms = db.scalar(select(func.count()).select_from(Room).where(Room.event_id == e.id))
    active = list(db.scalars(select(Session).where(Session.event_id == e.id,
                                                   Session.status != SessionStatus.CANCELLED)))
    no_room = [x.title for x in active if x.room_id is None]
    n_staff = db.scalar(select(func.count()).select_from(StaffAssignment).where(StaffAssignment.event_id == e.id))
    missing = []
    if not n_rooms:
        missing.append("Add at least one room")
    if not active:
        missing.append("Add at least one session")
    if no_room:
        missing.append(f"Choose a room for: {', '.join(no_room)}")
    if not n_staff:
        missing.append("Assign at least one gate staff member")
    return {"rooms": n_rooms, "sessions": len(active), "sessions_without_room": no_room, "staff": n_staff,
            "ready": not missing, "missing": missing}


def event_out(db: DbSessionT, e: Event) -> dict:
    stats = event_registration_stats(db, [e.id]).get(e.id, {})
    return {"id": e.id, "title": e.title, "description": e.description, "category": e.category,
            "starts_at": e.starts_at, "ends_at": e.ends_at, "timezone": e.timezone, "status": e.status,
            "moderation_note": e.moderation_note,
            "venue": {"name": e.venue.name, "address": e.venue.address} if e.venue else None,
            "session_count": stats.get("sessions", 0), "registration_count": stats.get("registrations", 0),
            "attendee_count": stats.get("attendees", 0), "capacity": stats.get("capacity", 0),
            "readiness": readiness(db, e)}


def _apply_session_links(db: DbSessionT, s: Session, event: Event, interest_ids, speaker_names, room_id):
    if room_id is not None:
        room = db.get(Room, room_id)
        if not room or room.event_id != event.id:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Room does not belong to this event")
        s.room = room
    if interest_ids is not None:
        tags = list(db.scalars(select(Interest).where(Interest.id.in_(interest_ids))))
        if len(tags) != len(set(interest_ids)):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "One or more interest ids do not exist")
        s.tags = tags
    if speaker_names is not None:
        speakers = []
        for name in dict.fromkeys(n.strip() for n in speaker_names if n.strip()):
            sp = db.scalar(select(Speaker).where(Speaker.name == name)) or Speaker(name=name)
            speakers.append(sp)
        s.speakers = speakers


def _check_session(db: DbSessionT, s: Session, event: Event):
    """Real-world rules for a session's time, room, speakers and capacity."""
    if s.ends_at <= s.starts_at:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The session must end after it starts")
    if s.starts_at < event.starts_at or s.ends_at > event.ends_at:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The session must be within the event dates")
    if s.room and s.capacity > s.room.capacity:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"Capacity is larger than {s.room.name} holds ({s.room.capacity})")
    if s.id is not None:
        taken = registered_counts(db, [s.id]).get(s.id, 0)
        if s.capacity < taken:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                f"{taken} people are already registered - capacity cannot be lower than that")

    overlapping = (select(Session).where(Session.event_id == event.id, Session.status != SessionStatus.CANCELLED,
                                         Session.starts_at < s.ends_at, Session.ends_at > s.starts_at))
    if s.id is not None:
        overlapping = overlapping.where(Session.id != s.id)
    others = list(db.scalars(overlapping.options(selectinload(Session.speakers))))
    if s.room:
        clash = next((o for o in others if o.room_id == s.room.id), None)
        if clash:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                f"{s.room.name} is already booked for “{clash.title}” at that time")
    names = {sp.name for sp in s.speakers}
    for o in others:
        busy = names & {sp.name for sp in o.speakers}
        if busy:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                f"{', '.join(sorted(busy))} is already speaking at “{o.title}” at that time")


# ---------- events ----------
@router.get("/events")
def my_events(db: DbSession, user: Manager):
    q = select(Event).order_by(Event.starts_at.desc())
    if user.role != Role.ADMIN:
        q = q.where(Event.organizer_id == user.id)
    return [event_out(db, e) for e in db.scalars(q)]


@router.post("/events", status_code=201)
def create_event(body: EventBody, db: DbSession, user: Manager):
    venue = Venue(name=body.venue_name, address=body.venue_address) if body.venue_name else None
    event = Event(organizer_id=user.id, venue=venue, title=body.title, description=body.description,
                  category=body.category, starts_at=body.starts_at, ends_at=body.ends_at,
                  timezone=body.timezone, status=EventStatus.DRAFT)
    db.add(event)
    db.flush()
    audit.record(db, user.id, "event.create", "event", event.id, title=event.title)
    db.commit()
    # Starts as a draft: the organizer adds rooms, sessions and gate staff, then submits it
    # to the administrators. Attendees see it only once an administrator approves it.
    return event_out(db, event)


@router.get("/events/{event_id}")
def get_event(event_id: int, db: DbSession, user: Manager):
    return event_out(db, owned_event(db, event_id, user))


@router.patch("/events/{event_id}")
def update_event(event_id: int, body: EventPatch, db: DbSession, user: Manager):
    event = owned_event(db, event_id, user, write=True)
    if body.starts_at and body.starts_at != event.starts_at and body.starts_at < datetime.now(UTC):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The event cannot start in the past")
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(event, field, value)
    if event.ends_at <= event.starts_at:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The event must end after it starts")
    first, last = db.execute(select(func.min(Session.starts_at), func.max(Session.ends_at)).where(
        Session.event_id == event.id, Session.status != SessionStatus.CANCELLED)).one()
    if first and (first < event.starts_at or last > event.ends_at):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Some sessions would fall outside these dates - move or cancel them first")
    audit.record(db, user.id, "event.update", "event", event.id, fields=sorted(body.model_fields_set))
    db.commit()
    return event_out(db, event)


@router.post("/events/{event_id}/submit")
def submit_event(event_id: int, db: DbSession, user: Publisher):
    """Send a draft or rejected event (back) to the administrators for approval."""
    event = owned_event(db, event_id, user, write=True)
    if event.status == EventStatus.PENDING_REVIEW:
        raise HTTPException(status.HTTP_409_CONFLICT, "This event is already waiting for approval")
    if event.status == EventStatus.PUBLISHED:
        raise HTTPException(status.HTTP_409_CONFLICT, "This event is already approved and published")
    if event.status not in (EventStatus.DRAFT, EventStatus.REJECTED):
        raise HTTPException(status.HTTP_409_CONFLICT, f"A {event.status} event cannot be submitted")
    ready = readiness(db, event)
    if not ready["ready"]:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Before sending it to the administrators: " + "; ".join(ready["missing"]))
    event.status, event.moderation_note = EventStatus.PENDING_REVIEW, None
    audit.record(db, user.id, "event.submit", "event", event.id)
    db.commit()
    emit(DomainEvent.EVENT_SUBMITTED, event_id=event.id, actor_id=user.id)
    return event_out(db, event)


@router.post("/events/{event_id}/unpublish")
def unpublish_event(event_id: int, db: DbSession, user: Publisher):
    """Hide a published event from attendees. Publishing it again needs a new approval."""
    event = owned_event(db, event_id, user, write=True)
    if event.status != EventStatus.PUBLISHED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only published events can be unpublished")
    event.status = EventStatus.DRAFT
    event.approved_by_id = event.approved_at = None     # publishing again needs a new approval
    audit.record(db, user.id, "event.unpublish", "event", event.id)
    db.commit()
    emit(DomainEvent.EVENT_UNPUBLISHED, event_id=event.id, actor_id=user.id)
    return event_out(db, event)


# ---------- availability: avoid clashes before submitting ----------
@router.get("/calendar")
def booked_calendar(db: DbSession, user: Manager):
    """Every event that holds dates on EventPass (approved or awaiting approval) plus the
    organizer's own events, so organizers can pick free dates and avoid clashes."""
    now = datetime.now(UTC)
    booked = (Event.status.in_([EventStatus.PUBLISHED, EventStatus.PENDING_REVIEW]))
    mine = (Event.organizer_id == user.id) & (Event.status != EventStatus.REMOVED)
    rows = db.execute(select(Event, User.name).join(User, User.id == Event.organizer_id)
                      .where(Event.ends_at > now, booked | mine).order_by(Event.starts_at)).all()
    return [{"id": e.id, "title": e.title, "status": e.status, "starts_at": e.starts_at, "ends_at": e.ends_at,
             "timezone": e.timezone, "venue": e.venue.name if e.venue else None, "organizer": name,
             "is_mine": e.organizer_id == user.id} for e, name in rows]


MIN_FREE_MINUTES = 15


def _clock(dt: datetime, tz: ZoneInfo) -> str:
    local = dt.astimezone(tz)
    return local.strftime("%I:%M %p").lstrip("0")


@router.get("/events/{event_id}/availability")
def room_availability(event_id: int, db: DbSession, user: Manager, date_: Annotated[str, Query(alias="date")]):
    """For one day of the event (event time zone): each room's booked sessions and free slots."""
    event = owned_event(db, event_id, user)
    tz = ZoneInfo(event.timezone)
    try:
        day = date.fromisoformat(date_)
    except ValueError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "date must be YYYY-MM-DD") from None
    day_start = datetime.combine(day, time(0), tz)
    start, end = max(day_start, event.starts_at), min(day_start + timedelta(days=1), event.ends_at)
    if start >= end:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "That date is outside the event")
    first = event.starts_at.astimezone(tz).date()
    days = [(first + timedelta(days=i)).isoformat()
            for i in range((event.ends_at.astimezone(tz).date() - first).days + 1)]

    sessions = list(db.scalars(select(Session).where(
        Session.event_id == event.id, Session.status != SessionStatus.CANCELLED, Session.room_id.is_not(None),
        Session.starts_at < end, Session.ends_at > start).order_by(Session.starts_at)))
    rooms = []
    for room in sorted(event.rooms, key=lambda r: r.name):
        booked = [x for x in sessions if x.room_id == room.id]
        free, cursor = [], start
        for x in booked:
            if (x.starts_at - cursor) >= timedelta(minutes=MIN_FREE_MINUTES):
                free.append((cursor, x.starts_at))
            cursor = max(cursor, x.ends_at)
        if (end - cursor) >= timedelta(minutes=MIN_FREE_MINUTES):
            free.append((cursor, end))
        rooms.append({
            "room_id": room.id, "name": room.name, "capacity": room.capacity,
            "booked": [{"session_id": x.id, "title": x.title, "starts_at": x.starts_at, "ends_at": x.ends_at,
                        "label": f"{_clock(x.starts_at, tz)} – {_clock(x.ends_at, tz)}"} for x in booked],
            "free": [{"starts_at": a, "ends_at": b, "label": f"{_clock(a, tz)} – {_clock(b, tz)}"} for a, b in free],
        })
    return {"date": day.isoformat(), "days": days, "timezone": event.timezone,
            "window": {"starts_at": start, "ends_at": end, "label": f"{_clock(start, tz)} – {_clock(end, tz)}"},
            "rooms": rooms}


# ---------- rooms ----------
@router.get("/events/{event_id}/rooms")
def list_rooms(event_id: int, db: DbSession, user: Manager):
    event = owned_event(db, event_id, user)
    return [{"id": r.id, "name": r.name, "capacity": r.capacity, "equipment": r.equipment or []}
            for r in sorted(event.rooms, key=lambda r: r.name)]


@router.post("/events/{event_id}/rooms", status_code=201)
def create_room(event_id: int, body: RoomBody, db: DbSession, user: Manager):
    event = owned_event(db, event_id, user, write=True)
    if any(r.name.lower() == body.name.lower() for r in event.rooms):
        raise HTTPException(status.HTTP_409_CONFLICT, "A room with this name already exists")
    room = Room(event_id=event.id, name=body.name, capacity=body.capacity, equipment=body.equipment)
    db.add(room)
    db.commit()
    return {"id": room.id, "name": room.name, "capacity": room.capacity, "equipment": room.equipment}


# ---------- sessions ----------
@router.get("/events/{event_id}/sessions")
def list_sessions(event_id: int, db: DbSession, user: Manager):
    owned_event(db, event_id, user)
    sessions = list(db.scalars(session_query().where(Session.event_id == event_id).order_by(Session.starts_at)))
    counts = registered_counts(db, [s.id for s in sessions])
    return [session_card(s, counts.get(s.id, 0)) for s in sessions]


@router.post("/events/{event_id}/sessions", status_code=201)
def create_session(event_id: int, body: SessionBody, db: DbSession, user: Manager):
    event = owned_event(db, event_id, user, write=True)
    s = Session(event_id=event.id, title=body.title, description=body.description,
                session_type=body.session_type, category=body.category, starts_at=body.starts_at,
                ends_at=body.ends_at, is_featured=body.is_featured, capacity=body.capacity or 0)
    s.event = event
    _apply_session_links(db, s, event, body.interest_ids, body.speaker_names, body.room_id)
    if not body.capacity:
        if not s.room:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Give a capacity or choose a room")
        s.capacity = s.room.capacity
    _check_session(db, s, event)
    db.add(s)
    db.flush()
    audit.record(db, user.id, "session.create", "session", s.id, title=s.title)
    db.commit()
    emit(DomainEvent.SESSION_CREATED, session_id=s.id, event_id=event.id, actor_id=user.id)
    return session_card(s, 0)


@router.patch("/sessions/{session_id}")
def update_session(session_id: int, body: SessionPatch, db: DbSession, user: Manager):
    s = owned_session(db, session_id, user, write=True)
    if s.status == SessionStatus.CANCELLED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cancelled sessions cannot be edited")
    data = body.model_dump(exclude_unset=True)
    links = {k: data.pop(k, None) for k in ("interest_ids", "speaker_names", "room_id")}
    old_slot = (s.starts_at, s.ends_at, s.room_id)
    for field, value in data.items():
        setattr(s, field, value)
    _apply_session_links(db, s, s.event, links["interest_ids"], links["speaker_names"], links["room_id"])
    _check_session(db, s, s.event)
    moved = (s.starts_at, s.ends_at, s.room.id if s.room else None) != old_slot
    if moved:
        s.status = SessionStatus.MOVED
    audit.record(db, user.id, "session.update", "session", s.id, fields=sorted(body.model_fields_set))
    db.commit()
    # Feature 10 (disruption recovery) subscribes to this with moved=True.
    emit(DomainEvent.SESSION_UPDATED, session_id=s.id, event_id=s.event_id, moved=moved,
         changed=sorted(body.model_fields_set), actor_id=user.id)
    return session_card(s, registered_counts(db, [s.id]).get(s.id, 0))


@router.post("/sessions/{session_id}/cancel")
def cancel_session(session_id: int, db: DbSession, user: Manager):
    s = owned_session(db, session_id, user, write=True)
    if s.status == SessionStatus.CANCELLED:
        raise HTTPException(status.HTTP_409_CONFLICT, "This session is already cancelled")
    s.status = SessionStatus.CANCELLED
    audit.record(db, user.id, "session.cancel", "session", s.id)
    db.commit()
    # Feature 10 picks this up to find affected attendees and rank alternatives.
    emit(DomainEvent.SESSION_CANCELLED, session_id=s.id, event_id=s.event_id, actor_id=user.id)
    return {"session_id": s.id, "status": s.status}


@router.post("/sessions/{session_id}/reinstate")
def reinstate_session(session_id: int, db: DbSession, user: Manager):
    """Undo a cancellation, if the room and speakers are still free."""
    s = owned_session(db, session_id, user, write=True)
    if s.status != SessionStatus.CANCELLED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only cancelled sessions can be reinstated")
    s.status = SessionStatus.SCHEDULED
    _check_session(db, s, s.event)
    audit.record(db, user.id, "session.reinstate", "session", s.id)
    db.commit()
    emit(DomainEvent.SESSION_UPDATED, session_id=s.id, event_id=s.event_id, moved=False, reinstated=True,
         changed=["status"], actor_id=user.id)
    return session_card(s, registered_counts(db, [s.id]).get(s.id, 0))


# ---------- gate staff ----------
@router.get("/events/{event_id}/staff")
def list_staff(event_id: int, db: DbSession, user: StaffManager):
    owned_event(db, event_id, user)
    rows = db.execute(select(StaffAssignment, User).join(User, User.id == StaffAssignment.user_id)
                      .where(StaffAssignment.event_id == event_id).order_by(User.name)).all()
    return [{"user_id": u.id, "name": u.name, "email": u.email, "phone": u.phone, "duty": a.duty,
             "is_active": u.is_active} for a, u in rows]


@router.post("/events/{event_id}/staff", status_code=201)
def create_staff(event_id: int, body: StaffBody, db: DbSession, user: StaffManager):
    """Creates a gate staff account (or links an existing gate staff user) to the event."""
    event = owned_event(db, event_id, user, write=True)
    email = body.email.lower()
    staff = db.scalar(select(User).where(User.email == email))
    if staff and staff.role != Role.GATE_STAFF:
        raise HTTPException(status.HTTP_409_CONFLICT, "This email belongs to a non-staff account")
    if not staff:
        staff = User(name=body.name, email=email, phone=body.phone, password_hash=hash_password(body.password),
                     role=Role.GATE_STAFF, email_verified=True)
        db.add(staff)
        db.flush()
    if db.scalar(select(StaffAssignment.id).where(StaffAssignment.user_id == staff.id,
                                                  StaffAssignment.event_id == event.id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "This staff member is already assigned to the event")
    db.add(StaffAssignment(user_id=staff.id, event_id=event.id, created_by_id=user.id, duty=body.duty))
    audit.record(db, user.id, "staff.assign", "user", staff.id, event_id=event.id, duty=body.duty)
    db.commit()
    return {"user_id": staff.id, "name": staff.name, "email": staff.email, "phone": staff.phone,
            "duty": body.duty, "is_active": staff.is_active}


@router.delete("/events/{event_id}/staff/{user_id}", status_code=204, response_class=Response)
def remove_staff(event_id: int, user_id: int, db: DbSession, user: StaffManager):
    owned_event(db, event_id, user, write=True)
    assignment = db.scalar(select(StaffAssignment).where(StaffAssignment.user_id == user_id,
                                                         StaffAssignment.event_id == event_id))
    if not assignment:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Staff assignment not found")
    db.delete(assignment)
    audit.record(db, user.id, "staff.unassign", "user", user_id, event_id=event_id)
    db.commit()


# ---------- announcements (Feature 4 "event notices") ----------
def announcement_out(a: Announcement) -> dict:
    return {"id": a.id, "event_id": a.event_id, "title": a.title, "body": a.body, "created_at": a.created_at}


@router.get("/events/{event_id}/announcements")
def list_announcements(event_id: int, db: DbSession, user: Manager):
    owned_event(db, event_id, user)
    rows = db.scalars(select(Announcement).where(Announcement.event_id == event_id)
                      .order_by(Announcement.created_at.desc(), Announcement.id.desc()))
    return [announcement_out(a) for a in rows]


@router.post("/events/{event_id}/announcements", status_code=201)
def post_announcement(event_id: int, body: AnnouncementBody, db: DbSession, user: Manager):
    """Post a notice to everyone attending the event. Only a published event that has not
    ended has an audience; registered attendees get it in their bell (if they want
    announcements) and every attendee of the event sees it on their dashboard."""
    event = owned_event(db, event_id, user, write=True)
    if event.status != EventStatus.PUBLISHED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Announcements can only be posted to a published event")
    if event.ends_at <= datetime.now(UTC):
        raise HTTPException(status.HTTP_409_CONFLICT, "This event has ended")
    a = Announcement(event_id=event.id, author_id=user.id, title=body.title.strip(), body=body.body.strip())
    db.add(a)
    db.flush()
    audit.record(db, user.id, "event.announce", "event", event.id, announcement_id=a.id, title=a.title)
    db.commit()
    emit(DomainEvent.EVENT_ANNOUNCED, announcement_id=a.id, event_id=event.id, actor_id=user.id)
    return announcement_out(a)


@router.delete("/events/{event_id}/announcements/{announcement_id}", status_code=204, response_class=Response)
def delete_announcement(event_id: int, announcement_id: int, db: DbSession, user: Manager):
    owned_event(db, event_id, user, write=True)
    a = db.get(Announcement, announcement_id)
    if not a or a.event_id != event_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Announcement not found")
    db.delete(a)
    audit.record(db, user.id, "event.announcement_delete", "event", event_id, announcement_id=announcement_id)
    db.commit()
