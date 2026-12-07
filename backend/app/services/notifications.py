"""Turns domain events into notifications for the people they affect.

Nothing here is invented: every notification is the result of a real action
(an organizer cancelling a session, an admin approving an organizer, an
attendee sending a connection request ...).
"""
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.core.events import DomainEvent, subscribe
from app.db.session import SessionLocal
from app.models import Announcement, Connection, Event, ScheduleItem, Session, SessionRegistration, User
from app.models.enums import Role
from app.models.notifications import Notification
from app.services.personalization import wants
from app.services.sessions import session_query, time_label


def notify(db: DbSession, user_ids, kind: str, title: str, body: str | None = None, link: str | None = None,
           *, event_id: int | None = None, session_id: int | None = None) -> None:
    """Create one notification per user, skipping users who switched this kind off (Feature 4
    preferences). `event_id` / `session_id` say what it is about, so stale notices can be hidden."""
    ids = sorted(set(user_ids))
    if not ids:
        return
    prefs = dict(db.execute(select(User.id, User.notification_prefs).where(User.id.in_(ids))).all())
    for uid in ids:
        if wants(prefs.get(uid), kind):
            db.add(Notification(user_id=uid, kind=kind, title=title, body=body, link=link,
                                event_id=event_id, session_id=session_id))


def affected_attendees(db: DbSession, session_ids: list[int]) -> set[int]:
    """Attendees who registered for, or saved, any of these sessions."""
    if not session_ids:
        return set()
    registered = db.scalars(select(SessionRegistration.attendee_id).where(
        SessionRegistration.session_id.in_(session_ids), SessionRegistration.status == "confirmed"))
    saved = db.scalars(select(ScheduleItem.attendee_id).where(ScheduleItem.session_id.in_(session_ids)))
    return set(registered) | set(saved)


@subscribe(DomainEvent.SESSION_CANCELLED)
def _session_cancelled(session_id: int, **_) -> None:
    with SessionLocal() as db:
        s = db.get(Session, session_id)
        notify(db, affected_attendees(db, [session_id]), "session.cancelled", f"“{s.title}” was cancelled",
               "It has been removed from your timetable. Check My Schedule for other sessions.", "/schedule",
               event_id=s.event_id, session_id=s.id)
        db.commit()


@subscribe(DomainEvent.SESSION_UPDATED)
def _session_changed(session_id: int, moved: bool = False, reinstated: bool = False, **_) -> None:
    if not (moved or reinstated):
        return
    with SessionLocal() as db:
        s = db.scalar(session_query().where(Session.id == session_id))
        where = f" in {s.room.name}" if s.room else ""
        if reinstated:
            title, body = f"“{s.title}” is back on", f"{time_label(s)}{where}."
        else:
            title, body = f"“{s.title}” has moved", f"New time: {time_label(s)}{where}. Re-check your timetable."
        notify(db, affected_attendees(db, [session_id]), "session.updated", title, body, "/schedule",
               event_id=s.event_id, session_id=s.id)
        db.commit()


def _event_taken_down(event_id: int, removed: bool, by_admin: bool = False) -> None:
    with SessionLocal() as db:
        e = db.get(Event, event_id)
        sessions = list(db.scalars(select(Session.id).where(Session.event_id == event_id)))
        what = ("removed by an administrator" if removed
                else "withdrawn by an administrator" if by_admin else "unpublished by the organizer")
        notify(db, affected_attendees(db, sessions), "event.unavailable", f"“{e.title}” was {what}",
               "Its sessions are no longer available.", "/schedule", event_id=e.id)
        if removed:
            notify(db, [e.organizer_id], "event.removed", f"Your event “{e.title}” was removed",
                   f"Reason: {e.moderation_note}" if e.moderation_note else None, f"/organizer/events/{e.id}",
                   event_id=e.id)
        db.commit()


@subscribe(DomainEvent.EVENT_REMOVED)
def _event_removed(event_id: int, **_) -> None:
    _event_taken_down(event_id, removed=True)


@subscribe(DomainEvent.EVENT_UNPUBLISHED)
def _event_unpublished(event_id: int, actor_id: int | None = None, **_) -> None:
    with SessionLocal() as db:
        by_admin = bool(actor_id) and db.get(User, actor_id).role == Role.ADMIN
    _event_taken_down(event_id, removed=False, by_admin=by_admin)


@subscribe(DomainEvent.EVENT_CANCELLED)
def _event_cancelled(event_id: int, reason: str | None = None, **_) -> None:
    """An administrator called the event off: tell the organizer and everyone affected."""
    with SessionLocal() as db:
        e = db.get(Event, event_id)
        sessions = list(db.scalars(select(Session.id).where(Session.event_id == event_id)))
        why = f"Reason: {reason}" if reason else None
        notify(db, affected_attendees(db, sessions), "event.cancelled", f"“{e.title}” has been cancelled",
               (why + ". " if why else "") + "Its sessions were removed from your timetable.", "/schedule",
               event_id=e.id)
        notify(db, [e.organizer_id], "event.cancelled", f"Your event “{e.title}” was cancelled by an administrator",
               why, f"/organizer/events/{e.id}", event_id=e.id)
        db.commit()


@subscribe(DomainEvent.ORGANIZER_REVIEWED)
def _organizer_reviewed(user_id: int, status: str, **_) -> None:
    with SessionLocal() as db:
        if status == "approved":
            notify(db, [user_id], "organizer.approved", "Your organizer account is approved",
                   "You can now create and publish events.", "/organizer")
        else:
            notify(db, [user_id], "organizer.rejected", "Your organizer application was not approved",
                   "Contact the EventPass administrators for details.", "/organizer")
        db.commit()


@subscribe(DomainEvent.CONNECTION_REQUESTED)
def _connection_requested(requester_id: int, addressee_id: int, **_) -> None:
    with SessionLocal() as db:
        name = db.get(User, requester_id).name
        notify(db, [addressee_id], "connection.requested", f"{name} wants to connect",
               "Open Networking → Requests to reply.", "/networking")
        db.commit()


@subscribe(DomainEvent.CONNECTION_RESPONDED)
def _connection_responded(connection_id: int, status: str, requester_id: int, addressee_id: int, **_) -> None:
    if status != "accepted":
        return        # declines are not announced
    with SessionLocal() as db:
        if not db.get(Connection, connection_id):
            return
        name = db.get(User, addressee_id).name
        notify(db, [requester_id], "connection.accepted", f"{name} accepted your connection request",
               "Their contact details are now in Networking → Connections.", "/networking")
        db.commit()


@subscribe(DomainEvent.EVENT_SUBMITTED)
def _event_submitted(event_id: int, **_) -> None:
    """Tell every active administrator that an event is waiting for approval."""
    with SessionLocal() as db:
        e = db.get(Event, event_id)
        organizer = db.get(User, e.organizer_id)
        admins = db.scalars(select(User.id).where(User.role == Role.ADMIN, User.is_active.is_(True)))
        notify(db, admins, "event.submitted", f"New event awaiting approval: “{e.title}”",
               f"Submitted by {organizer.name}. Review it in Admin Console → Event approvals.", "/admin?tab=approvals")
        db.commit()


@subscribe(DomainEvent.EVENT_REVIEWED)
def _event_reviewed(event_id: int, approved: bool, note: str | None = None, revoked: bool = False, **_) -> None:
    """Tell the organizer the administrator's decision."""
    with SessionLocal() as db:
        e = db.get(Event, event_id)
        if revoked:
            notify(db, [e.organizer_id], "event.revoked", f"Approval of “{e.title}” was withdrawn",
                   (f"Reason: {note}. " if note else "") + "It is hidden from attendees. Fix it and submit it again.",
                   f"/organizer/events/{e.id}")
        elif approved:
            notify(db, [e.organizer_id], "event.approved", f"“{e.title}” was approved",
                   "It is now published and visible to attendees." + (f" Note: {note}" if note else ""),
                   f"/organizer/events/{e.id}")
        else:
            notify(db, [e.organizer_id], "event.rejected", f"“{e.title}” was not approved",
                   f"Reason: {note}. Edit the event and submit it again." if note else
                   "Edit the event and submit it again.", f"/organizer/events/{e.id}")
        db.commit()


@subscribe(DomainEvent.EVENT_ANNOUNCED)
def _event_announced(announcement_id: int, **_) -> None:
    """An organizer's announcement reaches everyone registered for the event (who wants it)."""
    with SessionLocal() as db:
        a = db.get(Announcement, announcement_id)
        e = db.get(Event, a.event_id)
        attendees = db.scalars(select(SessionRegistration.attendee_id).join(
            Session, Session.id == SessionRegistration.session_id).where(
            Session.event_id == e.id, SessionRegistration.status == "confirmed"))
        notify(db, attendees, "event.announcement", f"{e.title}: {a.title}", a.body, "/dashboard", event_id=e.id)
        db.commit()
