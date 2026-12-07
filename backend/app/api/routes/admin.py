"""Common workflow 2 - administrator: organizer verification, user and
permission management, listing moderation, audit log."""
from datetime import UTC, datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select

from app.api.deps import CurrentUser, DbSession, require_permission, require_roles
from app.api.routes.auth import user_out
from app.core.events import DomainEvent, emit
from app.core.permissions import PERMISSIONS, effective_permissions
from app.models import AuditLog, Event, OrganizerProfile, Permission, Session, SessionRegistration, User
from app.models.enums import ApprovalStatus, EventStatus, Role, SessionStatus
from app.services import audit
from app.services.sessions import event_registration_stats, registered_counts, session_card, session_query

router = APIRouter(prefix="/api/admin", tags=["Admin"], dependencies=[Depends(require_roles(Role.ADMIN))])


class ReviewBody(BaseModel):
    note: str | None = Field(default=None, max_length=500)


class UserPatch(BaseModel):
    is_active: bool | None = None
    role: Role | None = None


class RolePermissions(BaseModel):
    permissions: list[str]


class ModerationBody(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


# ---------- overview ----------
@router.get("/overview")
def overview(db: DbSession):
    users = dict(db.execute(select(User.role, func.count()).group_by(User.role)).all())
    events = dict(db.execute(select(Event.status, func.count()).group_by(Event.status)).all())
    pending = db.scalar(select(func.count()).select_from(OrganizerProfile)
                        .where(OrganizerProfile.status == ApprovalStatus.PENDING))
    sessions = db.scalar(select(func.count()).select_from(Session).where(Session.status != SessionStatus.CANCELLED))
    return {"users_by_role": users, "events_by_status": events, "pending_organizers": pending,
            "pending_events": events.get(EventStatus.PENDING_REVIEW, 0),
            "total_events": sum(events.values()), "total_sessions": sessions}


# ---------- organizer applications ----------
@router.get("/organizers", dependencies=[Depends(require_permission("admin:organizers"))])
def list_organizers(db: DbSession, status_: Annotated[ApprovalStatus | None, Query(alias="status")] = None):
    q = select(OrganizerProfile, User).join(User, User.id == OrganizerProfile.user_id)
    if status_:
        q = q.where(OrganizerProfile.status == status_)
    rows = db.execute(q.order_by(OrganizerProfile.created_at.desc())).all()
    return [{
        "user_id": u.id, "name": u.name, "email": u.email, "phone": u.phone,
        "organization_name": p.organization_name, "contact_email": p.contact_email,
        "contact_phone": p.contact_phone, "website": p.website, "description": p.description,
        "status": p.status, "review_note": p.review_note, "applied_at": p.created_at,
        "reviewed_at": p.reviewed_at,
    } for p, u in rows]


def _review(db, admin: User, user_id: int, decision: ApprovalStatus, note: str | None):
    profile = db.get(OrganizerProfile, user_id)
    if not profile:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organizer application not found")
    profile.status, profile.review_note = decision, note
    profile.reviewed_by_id, profile.reviewed_at = admin.id, datetime.now(UTC)
    audit.record(db, admin.id, f"organizer.{'approve' if decision == ApprovalStatus.APPROVED else 'reject'}",
                 "user", user_id, note=note)
    db.commit()
    emit(DomainEvent.ORGANIZER_REVIEWED, user_id=user_id, status=decision, actor_id=admin.id)
    return {"user_id": user_id, "status": decision}


@router.post("/organizers/{user_id}/approve")
def approve_organizer(user_id: int, body: ReviewBody, db: DbSession,
                      admin: Annotated[User, Depends(require_permission("admin:organizers"))]):
    return _review(db, admin, user_id, ApprovalStatus.APPROVED, body.note)


@router.post("/organizers/{user_id}/reject")
def reject_organizer(user_id: int, body: ReviewBody, db: DbSession,
                     admin: Annotated[User, Depends(require_permission("admin:organizers"))]):
    return _review(db, admin, user_id, ApprovalStatus.REJECTED, body.note)


# ---------- users ----------
@router.get("/users", dependencies=[Depends(require_permission("admin:users"))])
def list_users(db: DbSession, role: Role | None = None, q: str | None = None,
               limit: Annotated[int, Query(ge=1, le=200)] = 50, offset: Annotated[int, Query(ge=0)] = 0):
    query = select(User)
    if role:
        query = query.where(User.role == role)
    if q:
        query = query.where(or_(User.name.ilike(f"%{q}%"), User.email.ilike(f"%{q}%")))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    users = list(db.scalars(query.order_by(User.id).limit(limit).offset(offset)))
    ids = [u.id for u in users]
    regs = {uid: (n, events) for uid, n, events in db.execute(
        select(SessionRegistration.attendee_id, func.count(), func.count(func.distinct(Session.event_id)))
        .join(Session, Session.id == SessionRegistration.session_id)
        .where(SessionRegistration.attendee_id.in_(ids), SessionRegistration.status == "confirmed",
               Session.status != SessionStatus.CANCELLED)
        .group_by(SessionRegistration.attendee_id))}
    orgs = dict(db.execute(select(OrganizerProfile.user_id, OrganizerProfile.organization_name)
                           .where(OrganizerProfile.user_id.in_(ids))).all())
    return {"total": total, "limit": limit, "offset": offset, "users": [
        {"id": u.id, "name": u.name, "email": u.email, "phone": u.phone, "role": u.role,
         "is_active": u.is_active, "email_verified": u.email_verified, "created_at": u.created_at,
         "organization": orgs.get(u.id),
         "registrations": regs.get(u.id, (0, 0))[0], "events_registered": regs.get(u.id, (0, 0))[1]}
        for u in users]}


@router.patch("/users/{user_id}")
def update_user(user_id: int, body: UserPatch, db: DbSession,
                admin: Annotated[User, Depends(require_permission("admin:users"))]):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if user.id == admin.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot change your own account here")
    changes = body.model_dump(exclude_none=True)
    for field, value in changes.items():
        setattr(user, field, value)
    if body.role == Role.ORGANIZER and not db.get(OrganizerProfile, user.id):
        db.add(OrganizerProfile(user_id=user.id, organization_name=user.name, contact_email=user.email,
                                status=ApprovalStatus.PENDING))
    audit.record(db, admin.id, "user.update", "user", user.id, **{k: str(v) for k, v in changes.items()})
    db.commit()
    return user_out(db, user)


# ---------- role permissions ----------
@router.get("/permissions", dependencies=[Depends(require_permission("admin:permissions"))])
def get_permissions(db: DbSession):
    return {
        "catalog": [{"key": k, "description": v} for k, v in PERMISSIONS.items()],
        "roles": {r.value: sorted(effective_permissions(db, r)) for r in Role},
        "editable_roles": [r.value for r in Role if r != Role.ADMIN],
    }


@router.put("/permissions/{role}")
def set_role_permissions(role: Role, body: RolePermissions, db: DbSession,
                         admin: Annotated[User, Depends(require_permission("admin:permissions"))]):
    if role == Role.ADMIN:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Administrator permissions cannot be changed")
    unknown = set(body.permissions) - set(PERMISSIONS)
    if unknown:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Unknown permissions: {sorted(unknown)}")
    before = effective_permissions(db, role)
    after = set(body.permissions)
    db.execute(delete(Permission).where(Permission.role == role))
    db.add_all(Permission(role=role, permission=p) for p in sorted(after))
    audit.record(db, admin.id, "permissions.update", "role", None, role=role.value,
                 granted=sorted(after - before), revoked=sorted(before - after))
    db.commit()
    return {"role": role, "permissions": sorted(after)}


# ---------- all events: running, upcoming, awaiting approval, rejected, cancelled, past ----------
def _phase(e: Event, now: datetime) -> str:
    """Where an event is in its life, for the admin's overview."""
    if e.status == EventStatus.PUBLISHED:
        if e.ends_at <= now:
            return "past"
        return "running" if e.starts_at <= now else "upcoming"
    return e.status


@router.get("/events", dependencies=[Depends(require_permission("admin:moderate"))])
def list_events(db: DbSession, status_: Annotated[EventStatus | None, Query(alias="status")] = None,
                phase: str | None = None):
    now = datetime.now(UTC)
    q = select(Event, User).join(User, User.id == Event.organizer_id)
    if status_:
        q = q.where(Event.status == status_)
    rows = db.execute(q.order_by(Event.starts_at)).all()
    stats = event_registration_stats(db, [e.id for e, _ in rows])
    out = []
    for e, u in rows:
        p = _phase(e, now)
        if phase and p != phase:
            continue
        out.append({"id": e.id, "title": e.title, "status": e.status, "phase": p,
                    "starts_at": e.starts_at, "ends_at": e.ends_at, "timezone": e.timezone,
                    "description": e.description, "category": e.category,
                    "venue": e.venue.name if e.venue else None,
                    "session_count": stats.get(e.id, {}).get("sessions", 0),
                    "capacity": stats.get(e.id, {}).get("capacity", 0),
                    "registrations": stats.get(e.id, {}).get("registrations", 0),
                    "attendees": stats.get(e.id, {}).get("attendees", 0),
                    "approved_at": e.approved_at,
                    "organizer": {"id": u.id, "name": u.name, "email": u.email},
                    "moderation_note": e.moderation_note})
    return out


# ---------- all sessions (the cards attendees see), across every event ----------
@router.get("/sessions", dependencies=[Depends(require_permission("admin:moderate"))])
def list_sessions(db: DbSession, event_id: int | None = None, q: str | None = None):
    """Every session on the platform with its event, time, room, speakers and registrations."""
    query = session_query().join(Session.event).order_by(Event.starts_at, Session.starts_at)
    if event_id:
        query = query.where(Session.event_id == event_id)
    if q:
        query = query.where(Session.title.ilike(f"%{q}%"))
    sessions = list(db.scalars(query))
    counts = registered_counts(db, [s.id for s in sessions])
    return [{**session_card(s, counts.get(s.id, 0)), "organizer_id": s.event.organizer_id} for s in sessions]


@router.get("/sessions/{session_id}/attendees", dependencies=[Depends(require_permission("admin:moderate"))])
def session_attendees(session_id: int, db: DbSession):
    s = db.get(Session, session_id)
    if not s:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
    rows = db.execute(select(User, SessionRegistration).join(
        SessionRegistration, SessionRegistration.attendee_id == User.id).where(
        SessionRegistration.session_id == session_id, SessionRegistration.status == "confirmed")
        .order_by(SessionRegistration.created_at)).all()
    return {"session": {"id": s.id, "title": s.title, "capacity": s.capacity},
            "total": len(rows),
            "attendees": [{"user_id": u.id, "name": u.name, "email": u.email, "phone": u.phone,
                           "email_verified": u.email_verified, "registered_at": r.created_at} for u, r in rows]}


@router.get("/events/{event_id}/attendees", dependencies=[Depends(require_permission("admin:moderate"))])
def event_attendees(event_id: int, db: DbSession):
    """Everyone registered for any session of the event that still takes place (cancelled sessions
    are left out, matching every other count), with their details and sessions."""
    event = db.get(Event, event_id)
    if not event:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Event not found")
    tz = ZoneInfo(event.timezone)
    rows = db.execute(
        select(User, Session, SessionRegistration)
        .join(SessionRegistration, SessionRegistration.attendee_id == User.id)
        .join(Session, Session.id == SessionRegistration.session_id)
        .where(Session.event_id == event_id, SessionRegistration.status == "confirmed",
               Session.status != SessionStatus.CANCELLED)
        .order_by(User.name, Session.starts_at)).all()
    people: dict[int, dict] = {}
    for u, sess, reg in rows:
        p = people.setdefault(u.id, {"user_id": u.id, "name": u.name, "email": u.email, "phone": u.phone,
                                     "email_verified": u.email_verified, "is_active": u.is_active,
                                     "account_created": u.created_at, "first_registered": reg.created_at,
                                     "sessions": []})
        p["first_registered"] = min(p["first_registered"], reg.created_at)
        p["sessions"].append({"session_id": sess.id, "title": sess.title, "status": sess.status,
                              "starts_at": sess.starts_at,
                              "when": sess.starts_at.astimezone(tz).strftime("%a %d %b, %I:%M %p"),
                              "registered_at": reg.created_at})
    return {"event": {"id": event.id, "title": event.title, "status": event.status, "timezone": event.timezone},
            "total_attendees": len(people), "total_registrations": len(rows), "attendees": list(people.values())}


# ---------- event approval (organizers submit, admins decide) ----------
def _review_event(db, admin: User, event_id: int, approve: bool, note: str | None):
    event = db.get(Event, event_id)
    if not event:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Event not found")
    if event.status != EventStatus.PENDING_REVIEW:
        raise HTTPException(status.HTTP_409_CONFLICT, f"This event is not waiting for approval (it is {event.status})")
    event.status = EventStatus.PUBLISHED if approve else EventStatus.REJECTED
    event.moderation_note = None if approve else note
    # The approval record attendees' listings check (see services/sessions.is_listed).
    event.approved_by_id, event.approved_at = (admin.id, datetime.now(UTC)) if approve else (None, None)
    audit.record(db, admin.id, "event.approve" if approve else "event.reject", "event", event.id, note=note)
    db.commit()
    emit(DomainEvent.EVENT_REVIEWED, event_id=event.id, approved=approve, note=note, actor_id=admin.id)
    if approve:
        emit(DomainEvent.EVENT_PUBLISHED, event_id=event.id, actor_id=admin.id)
    return {"id": event.id, "status": event.status}


@router.post("/events/{event_id}/approve")
def approve_event(event_id: int, body: ReviewBody, db: DbSession,
                  admin: Annotated[User, Depends(require_permission("admin:events"))]):
    return _review_event(db, admin, event_id, True, body.note)


@router.post("/events/{event_id}/reject")
def reject_event(event_id: int, body: ModerationBody, db: DbSession,
                 admin: Annotated[User, Depends(require_permission("admin:events"))]):
    """A reason is required so the organizer knows what to fix."""
    return _review_event(db, admin, event_id, False, body.reason)


def _moderate(db, admin: User, event_id: int, new_status: EventStatus, note: str | None, action: str):
    event = db.get(Event, event_id)
    if not event:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Event not found")
    old = event.status
    event.status, event.moderation_note = new_status, note
    if new_status != EventStatus.PUBLISHED:      # leaving "published" voids the approval
        event.approved_by_id = event.approved_at = None
    audit.record(db, admin.id, action, "event", event.id, previous_status=old, note=note)
    db.commit()
    return {"id": event.id, "status": event.status}


@router.post("/events/{event_id}/cancel")
def cancel_event(event_id: int, body: ModerationBody, db: DbSession,
                 admin: Annotated[User, Depends(require_permission("admin:events"))]):
    """Call off an approved (or pending) event, e.g. because of unforeseen circumstances.
    Final: the organizer can no longer change it. Organizer and attendees are notified."""
    event = db.get(Event, event_id)
    if not event:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Event not found")
    if event.status not in (EventStatus.PUBLISHED, EventStatus.PENDING_REVIEW):
        raise HTTPException(status.HTTP_409_CONFLICT, f"A {event.status} event cannot be cancelled")
    result = _moderate(db, admin, event_id, EventStatus.CANCELLED, body.reason, "event.cancel")
    emit(DomainEvent.EVENT_CANCELLED, event_id=event_id, reason=body.reason, actor_id=admin.id)
    return result


@router.post("/events/{event_id}/revoke")
def revoke_approval(event_id: int, body: ModerationBody, db: DbSession,
                    admin: Annotated[User, Depends(require_permission("admin:events"))]):
    """Withdraw the approval of a published event: it is hidden again and marked rejected,
    so the organizer can fix it and resubmit."""
    event = db.get(Event, event_id)
    if not event:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Event not found")
    if event.status != EventStatus.PUBLISHED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only approved (published) events can be revoked")
    result = _moderate(db, admin, event_id, EventStatus.REJECTED, body.reason, "event.revoke")
    emit(DomainEvent.EVENT_REVIEWED, event_id=event_id, approved=False, note=body.reason, revoked=True,
         actor_id=admin.id)
    emit(DomainEvent.EVENT_UNPUBLISHED, event_id=event_id, actor_id=admin.id)
    return result


@router.post("/events/{event_id}/remove")
def remove_event(event_id: int, body: ModerationBody, db: DbSession,
                 admin: Annotated[User, Depends(require_permission("admin:moderate"))]):
    event = db.get(Event, event_id)
    if event and event.status == EventStatus.REMOVED:
        raise HTTPException(status.HTTP_409_CONFLICT, "This listing is already removed")
    result = _moderate(db, admin, event_id, EventStatus.REMOVED, body.reason, "event.remove")
    emit(DomainEvent.EVENT_REMOVED, event_id=event_id, actor_id=admin.id)
    return result


@router.post("/events/{event_id}/restore")
def restore_event(event_id: int, db: DbSession,
                  admin: Annotated[User, Depends(require_permission("admin:moderate"))]):
    """Restored listings go back to draft so the organizer re-publishes deliberately."""
    event = db.get(Event, event_id)
    if event and event.status != EventStatus.REMOVED:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Only removed listings can be restored (it is {event.status})")
    return _moderate(db, admin, event_id, EventStatus.DRAFT, None, "event.restore")


# ---------- audit log ----------
@router.get("/audit-logs", dependencies=[Depends(require_permission("admin:audit"))])
def audit_logs(db: DbSession, _: CurrentUser, action: str | None = None,
               limit: Annotated[int, Query(ge=1, le=500)] = 100):
    q = select(AuditLog, User.name).outerjoin(User, User.id == AuditLog.actor_id)
    if action:
        q = q.where(AuditLog.action.ilike(f"{action}%"))
    rows = db.execute(q.order_by(AuditLog.id.desc()).limit(limit)).all()
    return [{"id": a.id, "at": a.created_at, "actor_id": a.actor_id, "actor": name, "action": a.action,
             "entity_type": a.entity_type, "entity_id": a.entity_id, "details": a.details} for a, name in rows]
