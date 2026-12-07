"""Module 1 / Feature 2 - Conflict-Free Smart Schedule Builder.

Attendees collect sessions they want ("Add to Schedule" on Discover, Feature 1).
Registering for a session adds it automatically and *locks* it. The optimizer
runs weighted interval scheduling (app/services/scheduler.py) with each
session's live Feature 1 match score x the attendee's own priority as its weight
(must attend = locked like a registration, high x2, normal x1, low x0.5), and
keeps the best conflict-free timetable. A full session the attendee is not
registered for cannot be attended, so it is left out. Suggestions fill free time with Feature 1
recommendations that do not clash.

Connections to other features (via app.core.events):
  REGISTRATION_CREATED   -> add the session to the attendee's schedule (locked)
  REGISTRATION_CANCELLED -> remove it again if it was only there because of the registration
  SESSION_CANCELLED      -> drop it from every timetable
"""
from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session as DbSessionT

from app.api.deps import DbSession, attendee_in_path
from app.core.events import DomainEvent, emit, subscribe
from app.db.session import SessionLocal
from app.models import Interaction, ScheduleItem, Session, SessionRegistration, User
from app.services.recommender import score_sessions, short_reason
from app.services.scheduler import Slot, find_conflicts, overlaps, weighted_interval_schedule
from app.services.sessions import (
    bookable_sessions,
    is_live,
    registered_counts,
    session_card,
    session_query,
)

router = APIRouter(prefix="/api", tags=["Feature 2 - Schedule"])

Planner = Annotated[User, Depends(attendee_in_path("schedule:manage"))]
MIN_WEIGHT = 1.0          # sessions with a 0% match still count when nothing else competes
# The attendee's override of a session's weight (its live Feature 1 score). "must" keeps it
# in the timetable whatever it costs, exactly like a registration.
PRIORITY = {"must": 1.0, "high": 2.0, "normal": 1.0, "low": 0.5}
PRIORITY_LABEL = {"must": "Must attend", "high": "High", "normal": "Normal", "low": "Low"}


class ScheduleBody(BaseModel):
    session_id: int


class PriorityBody(BaseModel):
    priority: Literal["must", "high", "normal", "low"]


class OptimizeBody(BaseModel):
    min_gap_minutes: int = Field(default=0, ge=0, le=120)   # walking time between sessions


# ---------- helpers ----------
def _registered_ids(db: DbSessionT, attendee_id: int) -> set[int]:
    return set(db.scalars(select(SessionRegistration.session_id).where(
        SessionRegistration.attendee_id == attendee_id, SessionRegistration.status == "confirmed")))


def _rows(db: DbSessionT, attendee_id: int) -> list[tuple[Session, ScheduleItem]]:
    return [tuple(r) for r in db.execute(
        session_query().add_columns(ScheduleItem)
        .join(ScheduleItem, ScheduleItem.session_id == Session.id)
        .where(ScheduleItem.attendee_id == attendee_id).order_by(Session.starts_at)).all()]


def _is_active(s: Session) -> bool:
    """Not cancelled, not over, and the event is still published (not unpublished/removed)."""
    return is_live(s)


def _attendable(s: Session, registered: set[int], counts: dict[int, int]) -> bool:
    """You can actually attend it: it still takes place, and you hold a seat or one is free.
    A full session you are not registered for cannot be in a real timetable."""
    return _is_active(s) and (s.id in registered or counts.get(s.id, 0) < s.capacity)


def _weight(item: ScheduleItem, score: float | None = None) -> float:
    base = max(item.preference_score if score is None else score, MIN_WEIGHT)
    return round(base * PRIORITY.get(item.priority, 1.0), 2)


def _slot(s: Session, item: ScheduleItem, locked: bool) -> Slot:
    return Slot(key=s.id, start=s.starts_at, end=s.ends_at, weight=_weight(item),
                locked=locked or item.priority == "must")


def _preference(db: DbSessionT, attendee_id: int, s: Session) -> float:
    scored = score_sessions(db, attendee_id, [s], include_unmatched=True)
    return float(scored[0].score) if scored else 0.0


def schedule_view(db: DbSessionT, attendee_id: int, gap: timedelta = timedelta(0)) -> dict:
    """Everything the My Schedule screen needs, with live conflicts."""
    rows = _rows(db, attendee_id)
    registered = _registered_ids(db, attendee_id)
    counts = registered_counts(db, [s.id for s, _ in rows])
    active = [(s, i) for s, i in rows if _attendable(s, registered, counts)]
    conflicts = find_conflicts([_slot(s, i, s.id in registered) for s, i in active], gap)
    titles = {s.id: s.title for s, _ in rows}
    optimized = any(i.in_timetable for _, i in rows)
    in_timetable = {s.id for s, i in active if i.in_timetable}
    # Live Feature 1 scores, so the numbers always match Discover (interests or saves may have changed).
    # (every session that still takes place - a full one keeps its real match score too).
    live_scores = {r.session.id: r.score for r in score_sessions(db, attendee_id,
                                                                 [s for s, _ in rows if _is_active(s)],
                                                                 include_unmatched=True)}

    items = []
    for s, item in rows:
        card = session_card(s, counts.get(s.id, 0))
        clashes = conflicts.get(s.id, [])
        score = live_scores.get(s.id, round(item.preference_score))
        items.append({
            **card,
            "preference_score": score,
            "priority": item.priority,
            "priority_label": PRIORITY_LABEL.get(item.priority, "Normal"),
            "weight": _weight(item, score),                    # what the optimizer uses
            "in_timetable": item.in_timetable,
            "source": item.source,
            "locked": s.id in registered,
            "available": _is_active(s),
            "attendable": _attendable(s, registered, counts),
            # every saved session it overlaps with ...
            "conflicts_with": [{"session_id": c, "title": titles[c]} for c in clashes],
            # ... and only those that are in the current timetable
            "clashes_with_timetable": [{"session_id": c, "title": titles[c]} for c in clashes if c in in_timetable],
        })
    timetable = [x for x in items if x["in_timetable"]]
    return {
        "items": items,
        "optimized": optimized,
        "summary": {
            "saved": len(items),
            "registered": sum(1 for x in items if x["locked"]),
            "conflicts": len(conflicts),
            "in_timetable": len(timetable),
            # 0 after optimizing; >0 only if something changed since (e.g. a session moved)
            "timetable_overlaps": sum(1 for x in timetable if x["clashes_with_timetable"]),
            "timetable_score": sum(x["preference_score"] for x in timetable),
        },
    }


def run_optimizer(db: DbSessionT, attendee_id: int, gap: timedelta = timedelta(0)):
    """Refresh Feature 1 weights, run weighted interval scheduling, save the result.
    Returns (rows, chosen ids, registered ids, slots by id)."""
    rows = _rows(db, attendee_id)
    registered = _registered_ids(db, attendee_id)
    counts = registered_counts(db, [s.id for s, _ in rows])
    active_sessions = [s for s, _ in rows if _attendable(s, registered, counts)]
    # Interests and views/saves may have changed since the sessions were added.
    fresh = {r.session.id: float(r.score)
             for r in score_sessions(db, attendee_id, active_sessions, include_unmatched=True)}
    for s, item in rows:
        if s.id in fresh:
            item.preference_score = fresh[s.id]
    slots = {s.id: _slot(s, item, s.id in registered) for s, item in rows if _attendable(s, registered, counts)}
    chosen = {slot.key for slot in weighted_interval_schedule(list(slots.values()), gap)}
    for s, item in rows:
        item.in_timetable = s.id in chosen
    db.commit()
    emit(DomainEvent.SCHEDULE_OPTIMIZED, attendee_id=attendee_id, kept=sorted(chosen))
    return rows, chosen, registered, slots


def _fits_timetable(db: DbSessionT, attendee_id: int, s: Session) -> bool:
    """For a session added after optimizing: True if it clashes with nothing in the timetable."""
    new = Slot(key=s.id, start=s.starts_at, end=s.ends_at, weight=0)
    kept = [(x, i) for x, i in _rows(db, attendee_id) if i.in_timetable and _is_active(x) and x.id != s.id]
    return bool(kept) and all(not overlaps(new, Slot(x.id, x.starts_at, x.ends_at, 0)) for x, _ in kept)


# ---------- endpoints ----------
@router.get("/attendees/{attendee_id}/schedule")
def get_schedule(db: DbSession, attendee: Planner,
                 min_gap_minutes: Annotated[int, Query(ge=0, le=120)] = 0):
    return schedule_view(db, attendee.id, timedelta(minutes=min_gap_minutes))


@router.post("/attendees/{attendee_id}/schedule", status_code=201)
def add_to_schedule(body: ScheduleBody, db: DbSession, attendee: Planner):
    s = db.scalar(session_query().where(Session.id == body.session_id))
    if not s or not _is_active(s):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found or no longer available")
    if db.scalar(select(ScheduleItem.id).where(ScheduleItem.attendee_id == attendee.id,
                                               ScheduleItem.session_id == s.id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Already in your schedule")
    score = _preference(db, attendee.id, s)
    # If a timetable exists, a session that fits joins it straight away (e.g. "Fill your free time").
    db.add(ScheduleItem(attendee_id=attendee.id, session_id=s.id, preference_score=score, source="manual",
                        in_timetable=_fits_timetable(db, attendee.id, s)))
    # Adding to the schedule is a strong "save" signal for Feature 1.
    if not db.scalar(select(Interaction.id).where(Interaction.user_id == attendee.id,
                                                  Interaction.session_id == s.id, Interaction.kind == "save")):
        db.add(Interaction(user_id=attendee.id, session_id=s.id, kind="save"))
    db.commit()
    emit(DomainEvent.SCHEDULE_ITEM_ADDED, attendee_id=attendee.id, session_id=s.id)
    view = schedule_view(db, attendee.id)
    added = next(x for x in view["items"] if x["session_id"] == s.id)
    return {"session_id": s.id, "preference_score": round(score), "conflicts_with": added["conflicts_with"]}


@router.delete("/attendees/{attendee_id}/schedule/{session_id}", status_code=204, response_class=Response)
def remove_from_schedule(session_id: int, db: DbSession, attendee: Planner):
    item = db.scalar(select(ScheduleItem).where(ScheduleItem.attendee_id == attendee.id,
                                                ScheduleItem.session_id == session_id))
    if not item:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not in your schedule")
    if session_id in _registered_ids(db, attendee.id):
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "You are registered for this session - cancel the registration to remove it")
    db.delete(item)
    db.commit()
    emit(DomainEvent.SCHEDULE_ITEM_REMOVED, attendee_id=attendee.id, session_id=session_id)


@router.patch("/attendees/{attendee_id}/schedule/{session_id}")
def set_priority(session_id: int, body: PriorityBody, db: DbSession, attendee: Planner):
    """The attendee overrides how much a saved session matters. If a timetable already exists it
    is rebuilt at once, so the change shows immediately."""
    item = db.scalar(select(ScheduleItem).where(ScheduleItem.attendee_id == attendee.id,
                                                ScheduleItem.session_id == session_id))
    if not item:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not in your schedule")
    item.priority = body.priority
    db.commit()
    if db.scalar(select(ScheduleItem.id).where(ScheduleItem.attendee_id == attendee.id,
                                               ScheduleItem.in_timetable.is_(True))):
        run_optimizer(db, attendee.id)
    view = schedule_view(db, attendee.id)
    return next(x for x in view["items"] if x["session_id"] == session_id)


@router.post("/attendees/{attendee_id}/schedule/optimize")
def optimize_schedule(body: OptimizeBody, db: DbSession, attendee: Planner):
    """Build the best conflict-free timetable from the attendee's saved sessions."""
    if not _rows(db, attendee.id):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Add sessions to your schedule first")
    gap = timedelta(minutes=body.min_gap_minutes)
    _, chosen, registered, by_id = run_optimizer(db, attendee.id, gap)

    view = schedule_view(db, attendee.id, gap)
    titles = {x["session_id"]: x["title"] for x in view["items"]}
    dropped = []
    for x in view["items"]:
        if x["in_timetable"]:
            continue
        if not x["available"]:
            reason = "This session was cancelled or has already ended"
        elif not x["attendable"]:
            reason = "Fully booked - you are not registered, so you cannot attend it"
        else:
            blockers = [k for k in chosen if k in by_id and overlaps(by_id[x["session_id"]], by_id[k], gap)]
            names = ", ".join(f"“{titles[k]}”" for k in blockers)
            if any(k in registered for k in blockers):
                why = "you registered for"
            elif any(by_id[k].locked for k in blockers):
                why = "you marked as must attend"
            else:
                why = "has more value in total (match score × your priority)"
            reason = f"Clashes with {names}, which {why}" if blockers else "Not part of the best combination"
        dropped.append({**x, "reason": reason})
    locked_clash = [x for x in view["items"] if x["locked"] and not x["in_timetable"] and x["available"]]
    must_clash = [x for x in view["items"] if x["priority"] == "must" and not x["locked"] and not x["in_timetable"]
                  and x["attendable"]]
    warnings = []
    if locked_clash:
        warnings.append("You are registered for sessions that overlap: " + ", ".join(x["title"] for x in locked_clash))
    if must_clash:
        warnings.append("Some must-attend sessions overlap, so not all could be kept: "
                        + ", ".join(x["title"] for x in must_clash))
    return {**view, "dropped": dropped, "warnings": warnings}


@router.get("/attendees/{attendee_id}/schedule/suggestions")
def schedule_suggestions(db: DbSession, attendee: Planner, limit: Annotated[int, Query(ge=1, le=20)] = 4,
                         min_gap_minutes: Annotated[int, Query(ge=0, le=120)] = 0):
    """Feature 1 recommendations that fit into the attendee's free time."""
    rows = _rows(db, attendee.id)
    registered = _registered_ids(db, attendee.id)
    taken = {s.id for s, _ in rows} | registered
    optimized = any(i.in_timetable for _, i in rows)
    seat_counts = registered_counts(db, [s.id for s, _ in rows])
    busy = [_slot(s, i, s.id in registered) for s, i in rows
            if _attendable(s, registered, seat_counts) and (i.in_timetable or s.id in registered or not optimized)]
    gap = timedelta(minutes=min_gap_minutes)

    event_ids = {s.event_id for s, _ in rows}
    candidates = [s for s in bookable_sessions(db) if s.id not in taken and (not event_ids or s.event_id in event_ids)]
    open_counts = registered_counts(db, [s.id for s in candidates])
    candidates = [s for s in candidates if open_counts.get(s.id, 0) < s.capacity]     # full: cannot be booked
    fits = []
    for r in score_sessions(db, attendee.id, candidates):
        slot = Slot(key=r.session.id, start=r.session.starts_at, end=r.session.ends_at, weight=r.score)
        if all(not overlaps(slot, b, gap) for b in busy):
            fits.append(r)
        if len(fits) == limit:
            break
    counts = registered_counts(db, [r.session.id for r in fits])
    return [{**session_card(r.session, counts.get(r.session.id, 0)), "match_score": r.score,
             "why": short_reason(r)} for r in fits]


# ---------- reactions to other features ----------
@subscribe(DomainEvent.REGISTRATION_CREATED)
def _add_registered_session(session_id: int, attendee_id: int, **_) -> None:
    with SessionLocal() as db:
        already_saved = db.scalar(select(ScheduleItem.id).where(ScheduleItem.attendee_id == attendee_id,
                                                                ScheduleItem.session_id == session_id))
        if not already_saved:
            s = db.scalar(session_query().where(Session.id == session_id))
            db.add(ScheduleItem(attendee_id=attendee_id, session_id=session_id,
                                preference_score=_preference(db, attendee_id, s), source="registration"))
            db.commit()
        # A registered session always wins (even one that was already saved): if a timetable
        # exists, rebuild it around this session.
        if db.scalar(select(ScheduleItem.id).where(ScheduleItem.attendee_id == attendee_id,
                                                   ScheduleItem.in_timetable.is_(True))):
            run_optimizer(db, attendee_id)


@subscribe(DomainEvent.REGISTRATION_CANCELLED)
def _remove_registered_session(session_id: int, attendee_id: int, **_) -> None:
    with SessionLocal() as db:
        item = db.scalar(select(ScheduleItem).where(ScheduleItem.attendee_id == attendee_id,
                                                    ScheduleItem.session_id == session_id))
        if item and item.source == "registration":
            db.delete(item)
            db.commit()


@subscribe(DomainEvent.SESSION_CANCELLED)
def _drop_cancelled_session(session_id: int, **_) -> None:
    with SessionLocal() as db:
        db.execute(update(ScheduleItem).where(ScheduleItem.session_id == session_id).values(in_timetable=False))
        db.commit()
