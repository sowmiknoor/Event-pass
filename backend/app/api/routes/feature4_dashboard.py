"""Module 1 / Feature 4 - Dynamic Event Experience Personalization (attendee home dashboard).

This feature orchestrates the outputs of the other features instead of re-implementing
them, and orders the result with the policy in app/services/personalization.py:

  up_next        registered sessions still to come (Feature 2 registrations), countdown,
                 reminders within 24 h, clashes between your own registrations
  action_needed  things only you can fix: overlapping registrations, saved sessions that
                 overlap (Feature 2 conflicts), saved sessions that were cancelled, saved
                 sessions running out of seats or starting soon, pending connection requests
  notices        organizer announcements for your events and still-relevant changes to
                 your sessions (notifications about finished sessions/events are dropped)
  recommended    Feature 1 recommendations, flagged when related to a session you registered
                 for or clashing with one
  networking     Feature 3 matches you are not yet connected with, pending requests
  my_events      events you attend: dates, your sessions, ticket and entry window if issued
  get_started    set-up checklist (fallback for new attendees)
  popular        popular / featured sessions (fallback when there is nothing personal yet)

Notification preferences (GET/PUT .../notification-preferences) switch optional parts off.
"""
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session as DbSessionT

from app.api.deps import DbSession, attendee_in_path
from app.api.routes.feature1_recommender import (
    discover,
    open_for_registration,
    recommendation_cards,
    registered_session_ids,
)
from app.api.routes.feature2_schedule import schedule_view
from app.models import (
    Announcement,
    Connection,
    EntrySlot,
    EntrySlotAssignment,
    Event,
    NetworkingProfile,
    Notification,
    Session,
    Ticket,
    User,
)
from app.models.enums import ConnectionStatus, SessionStatus
from app.services import audit
from app.services.networking import load_people, match
from app.services.personalization import (
    ALWAYS_ON,
    NOTICE_HALF_LIFE,
    NOTICE_MAX_AGE_DAYS,
    PREFERENCES,
    REMINDER_WINDOW_HOURS,
    SESSION_HALF_LIFE,
    SUGGESTION_HALF_LIFE,
    Component,
    decay,
    hours_until,
    order,
    preferences,
    until_text,
)
from app.services.recommender import MIN_INTERESTS, attendee_interests, score_sessions
from app.services.sessions import (
    bookable_sessions,
    date_label,
    is_listed,
    is_live,
    registered_counts,
    session_card,
    session_query,
)

router = APIRouter(prefix="/api", tags=["Feature 4 - Personalized Dashboard"])
Viewer = Annotated[User, Depends(attendee_in_path("dashboard:view"))]

SEVERITY = {"high": 0.95, "medium": 0.7, "low": 0.45}
UP_NEXT_LIMIT, RECOMMEND_LIMIT, NOTICE_LIMIT, MATCH_LIMIT = 5, 4, 6, 3


class PreferencesBody(BaseModel):
    reminders: bool | None = None
    announcements: bool | None = None
    networking: bool | None = None
    recommendations: bool | None = None


def _prefs_out(user: User) -> dict:
    return {"preferences": preferences(user.notification_prefs),
            "options": [{"key": k, "label": v} for k, v in PREFERENCES.items()],
            "always_on": ALWAYS_ON}


@router.get("/attendees/{attendee_id}/notification-preferences")
def get_preferences(attendee: Viewer):
    return _prefs_out(attendee)


@router.put("/attendees/{attendee_id}/notification-preferences")
def save_preferences(body: PreferencesBody, db: DbSession, attendee: Viewer):
    changes = body.model_dump(exclude_none=True)
    attendee.notification_prefs = {**preferences(attendee.notification_prefs), **changes}
    audit.record(db, attendee.id, "preferences.update", "user", attendee.id, **changes)
    db.commit()
    return _prefs_out(attendee)


@router.get("/attendees/{attendee_id}/dashboard")
def get_dashboard(db: DbSession, attendee: Viewer):
    return build_dashboard(db, attendee, datetime.now(UTC))


# ---------------------------------------------------------------- helpers
def _overlap(a: Session, b: Session) -> bool:
    return a.starts_at < b.ends_at and b.starts_at < a.ends_at


def _session_item(s: Session, registered: int, now: datetime) -> dict:
    minutes = (s.starts_at - now).total_seconds() / 60
    return {**session_card(s, registered), "starts_in_minutes": round(minutes),
            "starts_in": until_text(minutes), "happening_now": s.starts_at <= now < s.ends_at}


def _age_hours(created: datetime, now: datetime) -> float:
    return max(0.0, (now - created).total_seconds() / 3600)


# ---------------------------------------------------------------- components
def _up_next(live_regs: list[Session], counts: dict, prefs: dict, now: datetime) -> Component | None:
    if not live_regs:
        return None
    items = []
    for s in live_regs[:UP_NEXT_LIMIT]:
        item = _session_item(s, counts.get(s.id, 0), now)
        item["clashes_with"] = [{"session_id": o.id, "title": o.title} for o in live_regs
                                if o.id != s.id and _overlap(s, o)]
        hours = hours_until(s.starts_at, now)
        if prefs["reminders"] and (item["happening_now"] or 0 < hours <= REMINDER_WINDOW_HOURS):
            where = f" in {s.room.name}" if s.room else ""
            item["reminder"] = ("Happening now" if item["happening_now"] else f"Starts {item['starts_in']}") + where
        items.append(item)
    first = live_regs[0]
    hours = hours_until(first.starts_at, now)
    soon = hours <= REMINDER_WINDOW_HOURS
    reasons = [f"“{first.title}” " + ("is happening now" if hours <= 0 else f"starts {until_text(hours * 60)}"),
               f"You have {len(live_regs)} upcoming registered session{'s' if len(live_regs) != 1 else ''}"]
    return Component("up_next", "Up next for you", urgency=decay(hours, SESSION_HALF_LIFE), relevance=1.0,
                     state=1.0 if soon else 0.6, reasons=reasons,
                     data={"items": items, "total": len(live_regs)})


def _action_needed(db: DbSessionT, attendee: User, live_regs: list[Session], view: dict, prefs: dict,
                   opted_in: bool, now: datetime) -> Component | None:
    actions = []

    def add(kind: str, severity: str, text: str, link: str, session_ids=(), starts_at: datetime | None = None):
        timing = 1.0 if starts_at is None else 0.5 + 0.5 * decay(hours_until(starts_at, now), 24)
        actions.append({"kind": kind, "severity": severity, "text": text, "link": link,
                        "session_ids": list(session_ids), "urgency": round(SEVERITY[severity] * timing, 3)})

    for i, a in enumerate(live_regs):                          # you cannot be in two rooms at once
        for b in live_regs[i + 1:]:
            if _overlap(a, b):
                add("registration_clash", "high",
                    f"You are registered for “{a.title}” and “{b.title}” at the same time - cancel one",
                    "/schedule", [a.id, b.id], min(a.starts_at, b.starts_at))

    s = view["summary"]
    if not view["optimized"] and s["conflicts"] > 0:
        add("saved_conflicts", "medium",
            f"{s['conflicts']} sessions in your schedule overlap - build a conflict-free timetable", "/schedule")
    elif view["optimized"] and s["timetable_overlaps"] > 0:
        add("timetable_outdated", "medium", "Your timetable has overlaps after a schedule change - rebuild it",
            "/schedule")

    for item in view["items"]:
        ends = datetime.fromisoformat(item["ends_at"])
        starts = datetime.fromisoformat(item["starts_at"])
        if not item["available"] and ends > now:               # cancelled or withdrawn, not merely over
            what = "was cancelled" if item["status"] == SessionStatus.CANCELLED else "is no longer available"
            add("unavailable", "medium", f"“{item['title']}” {what} - remove it from your schedule", "/schedule",
                [item["session_id"]], starts)
        elif item["available"] and not item["locked"]:          # saved, not registered
            hours = hours_until(starts, now)
            if item["seat_label"] == "Few seats left":
                add("few_seats", "medium", f"Only {item['seats_left']} seats left in “{item['title']}” you saved"
                    " - register to keep a place", "/schedule", [item["session_id"]], starts)
            elif item["seat_label"] == "Full":
                add("saved_full", "low", f"“{item['title']}” you saved is now fully booked", "/schedule",
                    [item["session_id"]], starts)
            elif 0 < hours <= 48:
                add("saved_soon", "low", f"“{item['title']}” you saved starts {until_text(hours * 60)}"
                    " - register if you are going", "/schedule", [item["session_id"]], starts)

    if prefs["networking"] and opted_in:
        pending = db.scalars(select(Connection.id).where(Connection.addressee_id == attendee.id,
                                                         Connection.status == ConnectionStatus.PENDING)).all()
        if pending:
            add("connection_requests", "low",
                f"{len(pending)} {'person wants' if len(pending) == 1 else 'people want'} to connect with you",
                "/networking")

    if not actions:
        return None
    actions.sort(key=lambda a: -a["urgency"])
    reasons = [f"{len(actions)} thing{'s' if len(actions) != 1 else ''} need your attention",
               f"Most urgent: {actions[0]['text']}"]
    return Component("action_needed", "Needs your attention", urgency=actions[0]["urgency"], relevance=1.0,
                     state=min(1.0, len(actions) / 3), reasons=reasons, data={"items": actions})


def _notices(db: DbSessionT, attendee: User, my_event_ids: set[int], prefs: dict, now: datetime) -> Component | None:
    notices = []
    if prefs["announcements"] and my_event_ids:
        for a, e in db.execute(select(Announcement, Event).join(Event, Event.id == Announcement.event_id).where(
                Announcement.event_id.in_(my_event_ids), Event.ends_at > now)):
            if is_listed(e):
                notices.append({"kind": "announcement", "title": a.title, "body": a.body, "event_id": e.id,
                                "event_title": e.title, "created_at": a.created_at, "link": f"/events/{e.id}",
                                "unread": _age_hours(a.created_at, now) <= NOTICE_HALF_LIFE, "about_mine": True})
    rows = db.execute(
        select(Notification, Event, Session)
        .outerjoin(Event, Event.id == Notification.event_id).outerjoin(Session, Session.id == Notification.session_id)
        .where(Notification.user_id == attendee.id, Notification.read_at.is_(None),
               Notification.kind.not_in(["event.announcement", "connection.requested", "connection.accepted"]))
        .order_by(Notification.id.desc()).limit(50)).all()
    for n, e, s in rows:
        if s is not None and s.ends_at <= now:
            continue                                            # the session is over: no longer relevant
        if e is not None and e.ends_at <= now:
            continue                                            # the event is over
        if e is None and s is None and _age_hours(n.created_at, now) > 24 * NOTICE_MAX_AGE_DAYS:
            continue
        notices.append({"kind": n.kind, "title": n.title, "body": n.body, "event_id": n.event_id,
                        "session_id": n.session_id, "created_at": n.created_at, "link": n.link,
                        "notification_id": n.id, "unread": True,
                        "about_mine": n.event_id in my_event_ids or n.session_id is not None})
    if not notices:
        return None
    notices.sort(key=lambda x: x["created_at"], reverse=True)
    newest = _age_hours(notices[0]["created_at"], now)
    changes = sum(1 for x in notices if x["kind"] != "announcement")
    reasons = [f"Newest notice posted {round(newest)} h ago" if newest >= 1 else "A notice was just posted",
               f"{changes} change{'s' if changes != 1 else ''} to your sessions or events" if changes
               else f"{len(notices)} announcement{'s' if len(notices) != 1 else ''} for your events"]
    return Component("notices", "Event notices", urgency=decay(newest, NOTICE_HALF_LIFE),
                     relevance=1.0 if any(x["about_mine"] for x in notices) else 0.6,
                     state=1.0 if changes else 0.5, reasons=reasons,
                     data={"items": notices[:NOTICE_LIMIT], "total": len(notices)})


def _recommended(db: DbSessionT, attendee: User, n_interests: int, registered_ids: set[int],
                 live_regs: list[Session], now: datetime) -> Component | None:
    candidates = open_for_registration(db, [s for s in bookable_sessions(db) if s.id not in registered_ids])
    scored = score_sessions(db, attendee.id, candidates)[:RECOMMEND_LIMIT]
    if not scored:
        return None
    cards = recommendation_cards(db, scored, registered_ids, n_interests)
    tags_of = {s.id: {t.id for t in s.tags} for s in live_regs}
    for card, r in zip(cards, scored, strict=True):
        mine = {t.id for t in r.session.tags}
        card["related_to"] = [{"session_id": s.id, "title": s.title} for s in live_regs if tags_of[s.id] & mine][:2]
    top = cards[0]
    hours = hours_until(scored[0].session.starts_at, now)
    needs_plans = len(live_regs) < 2
    reasons = [f"Top match “{top['title']}” scores {top['match_score']}% ({top['why']})",
               "You have few sessions planned yet" if needs_plans else
               f"You already have {len(live_regs)} sessions planned"]
    return Component("recommended", "Recommended for you", urgency=0.6 * decay(hours, SUGGESTION_HALF_LIFE),
                     relevance=top["match_score"] / 100, state=1.0 if needs_plans else 0.4, reasons=reasons,
                     data={"items": cards})


def _popular(db: DbSessionT, has_interests: bool) -> Component | None:
    popular = discover(db, "popular", 3)["sessions"]
    featured = discover(db, "featured", 3)["sessions"]
    if not popular and not featured:
        return None
    reasons = ["Add interests to get personal recommendations" if not has_interests
               else "None of the open sessions match your interests yet"]
    return Component("popular", "Popular and featured sessions", urgency=0.2, relevance=0.3,
                     state=1.0 if not has_interests else 0.5, reasons=reasons,
                     data={"popular": popular, "featured": featured})


def _networking(db: DbSessionT, attendee: User, profile: NetworkingProfile | None,
                has_interests: bool) -> Component | None:
    if not profile or not profile.opted_in:
        if not has_interests:
            return None
        return Component("networking", "Meet people with your interests", urgency=0.05, relevance=0.3, state=0.4,
                         reasons=["Networking is off - turn it on to get matched with attendees like you"],
                         data={"opted_in": False, "items": [], "pending_incoming": 0, "connections": 0})
    conns = list(db.scalars(select(Connection).where(or_(Connection.requester_id == attendee.id,
                                                         Connection.addressee_id == attendee.id))))
    linked = {c.addressee_id if c.requester_id == attendee.id else c.requester_id for c in conns}
    pending_in = sum(1 for c in conns if c.addressee_id == attendee.id and c.status == ConnectionStatus.PENDING)
    connected = sum(1 for c in conns if c.status == ConnectionStatus.ACCEPTED)
    people = load_people(db)
    me = people.pop(attendee.id, None)
    ranked = match(me, list(people.values())) if me else []
    suggestions = [m for m in ranked if m["user_id"] not in linked][:MATCH_LIMIT]   # skip existing / declined
    if not suggestions and not pending_in:
        return None
    top = suggestions[0]["match_score"] if suggestions else 0
    reasons = []
    if pending_in:
        reasons.append(f"{pending_in} connection request{'s' if pending_in != 1 else ''} waiting for you")
    if suggestions:
        reasons.append(f"Best new match: {suggestions[0]['name']} ({top}%)")
    items = [{k: m[k] for k in ("user_id", "name", "headline", "match_score", "shared_interests", "shared_skills",
                                "shared_sessions", "complementary_goals")} for m in suggestions]
    return Component("networking", "People you could meet", urgency=0.7 if pending_in else 0.15,
                     relevance=top / 100, state=1.0 if connected == 0 else 0.5, reasons=reasons,
                     data={"opted_in": True, "items": items, "pending_incoming": pending_in,
                           "connections": connected})


def _my_events(db: DbSessionT, attendee: User, live_regs: list[Session], now: datetime) -> Component | None:
    if not live_regs:
        return None
    by_event: dict[int, list[Session]] = {}
    for s in live_regs:
        by_event.setdefault(s.event_id, []).append(s)
    ids = list(by_event)
    tickets = {t.event_id: t for t in db.scalars(select(Ticket).where(Ticket.attendee_id == attendee.id,
                                                                      Ticket.event_id.in_(ids)))}
    slots = {a.event_id: slot for a, slot in db.execute(
        select(EntrySlotAssignment, EntrySlot).join(EntrySlot, EntrySlot.id == EntrySlotAssignment.slot_id)
        .where(EntrySlotAssignment.attendee_id == attendee.id, EntrySlotAssignment.event_id.in_(ids)))}
    items = []
    for event_id, sessions in by_event.items():
        e = sessions[0].event
        profile = e.organizer.organizer_profile if e.organizer else None
        minutes = (e.starts_at - now).total_seconds() / 60
        t, slot = tickets.get(event_id), slots.get(event_id)
        items.append({
            "event_id": e.id, "title": e.title, "organizer": profile.organization_name if profile else None,
            "venue": e.venue.name if e.venue else None, "date_label": date_label(sessions[0]),
            "starts_at": e.starts_at, "running": e.starts_at <= now < e.ends_at,
            "starts_in": until_text(minutes), "your_sessions": len(sessions),
            "ticket": {"status": t.status, "code": t.code, "checked_in": t.checked_in_at is not None} if t else None,
            "entry_window": {"starts_at": slot.starts_at, "ends_at": slot.ends_at} if slot else None})
    items.sort(key=lambda x: x["starts_at"])
    hours = hours_until(items[0]["starts_at"], now)
    first = items[0]
    reasons = [f"You are attending {len(items)} event{'s' if len(items) != 1 else ''}",
               f"“{first['title']}” " + ("is running now" if first["running"] else f"starts {first['starts_in']}")]
    return Component("my_events", "Your events", urgency=0.8 * decay(hours, 72), relevance=0.9, state=0.7,
                     reasons=reasons, data={"items": items})


def _get_started(attendee: User, n_interests: int, ever_registered: bool, view: dict,
                 opted_in: bool) -> Component | None:
    steps = [
        {"key": "verify_email", "label": "Verify your email address", "done": attendee.email_verified,
         "link": None, "action": "request_verification"},
        {"key": "interests", "label": f"Pick at least {MIN_INTERESTS} interests", "done": n_interests >= MIN_INTERESTS,
         "link": "/discover"},
        {"key": "register", "label": "Register for your first session", "done": ever_registered, "link": "/discover"},
        {"key": "timetable", "label": "Build a conflict-free timetable", "link": "/schedule",
         "done": view["optimized"] or view["summary"]["saved"] < 2},
        {"key": "networking", "label": "Turn on networking to meet attendees", "done": opted_in,
         "link": "/networking"},
    ]
    essential = [s for s in steps if s["key"] in ("verify_email", "interests", "register")]
    if all(s["done"] for s in essential):
        return None
    done = sum(s["done"] for s in steps)
    todo = next(s for s in essential if not s["done"])
    return Component("get_started", "Get started", urgency=0.8 if n_interests < MIN_INTERESTS else 0.4,
                     relevance=1 - done / len(steps), state=1.0,
                     reasons=[f"{done} of {len(steps)} set-up steps done", f"Next: {todo['label'].lower()}"],
                     data={"steps": steps, "done": done})


# ---------------------------------------------------------------- assembly
def build_dashboard(db: DbSessionT, attendee: User, now: datetime) -> dict:
    prefs = preferences(attendee.notification_prefs)
    n_interests = len(attendee_interests(db, attendee.id))
    registered_ids = registered_session_ids(db, attendee.id)
    regs = list(db.scalars(session_query().where(Session.id.in_(registered_ids))
                           .order_by(Session.starts_at, Session.id))) if registered_ids else []
    live_regs = [s for s in regs if is_live(s)]
    counts = registered_counts(db, [s.id for s in live_regs])
    my_event_ids = {s.event_id for s in regs if s.status != SessionStatus.CANCELLED}
    view = schedule_view(db, attendee.id)                       # Feature 2: saved sessions + conflicts
    profile = db.get(NetworkingProfile, attendee.id)
    opted_in = bool(profile and profile.opted_in)

    built = [
        _up_next(live_regs, counts, prefs, now),
        _action_needed(db, attendee, live_regs, view, prefs, opted_in, now),
        _notices(db, attendee, my_event_ids, prefs, now),
        _my_events(db, attendee, live_regs, now),
        _get_started(attendee, n_interests, bool(regs), view, opted_in),
    ]
    rec = _recommended(db, attendee, n_interests, registered_ids, live_regs, now) \
        if n_interests and prefs["recommendations"] else None
    built.append(rec)
    if rec is None:                                             # fallback when nothing personal to suggest
        built.append(_popular(db, n_interests > 0))
    if prefs["networking"]:
        built.append(_networking(db, attendee, profile, n_interests > 0))
    components = order([c for c in built if c is not None])

    unread = db.scalar(select(func.count()).select_from(Notification).where(
        Notification.user_id == attendee.id, Notification.read_at.is_(None)))
    connections = db.scalar(select(func.count()).select_from(Connection).where(
        or_(Connection.requester_id == attendee.id, Connection.addressee_id == attendee.id),
        Connection.status == ConnectionStatus.ACCEPTED))
    return {
        "attendee": {"id": attendee.id, "name": attendee.name},
        "generated_at": now,
        "headline": components[0].reasons[0] if components else "Nothing scheduled yet",
        "summary": {"upcoming_sessions": len(live_regs), "saved_sessions": view["summary"]["saved"],
                    "events": len({s.event_id for s in live_regs}), "interests": n_interests,
                    "connections": connections, "unread_notifications": unread},
        "preferences": prefs,
        "components": [c.out() for c in components],
    }

