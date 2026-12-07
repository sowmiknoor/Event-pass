"""Module 1 / Feature 1 - Interest-Based Event Experience Recommender.

Endpoints match the Postman collection (API 1-8). Attendee routes need the
attendee's own login (Bearer token, or `X-User-Id` in development).
Scoring lives in app/services/recommender.py so other features can reuse it.
"""
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, field_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session as DbSessionT

from app.api.deps import DbSession, attendee_in_path
from app.core.events import DomainEvent, emit
from app.models import AttendeeInterest, Interaction, Interest, NetworkingProfile, Session, SessionRegistration, User
from app.models.enums import SessionStatus
from app.services.networking import clean_skills
from app.services.recommender import (
    MIN_INTERESTS,
    ScoredSession,
    attendee_interests,
    attendee_skills,
    long_reason,
    score_sessions,
    short_reason,
)
from app.services.sessions import (
    bookable_sessions,
    event_day,
    recent_registration_counts,
    registered_counts,
    session_card,
)

router = APIRouter(prefix="/api", tags=["Feature 1 - Recommender"])

InterestEditor = Annotated[User, Depends(attendee_in_path("interests:manage"))]
RecommendationViewer = Annotated[User, Depends(attendee_in_path("recommendations:view"))]


class InterestListBody(BaseModel):
    interest_ids: list[int]


class InterestBody(BaseModel):
    interest_id: int


class SkillsBody(BaseModel):
    skills: list[str]

    @field_validator("skills")
    @classmethod
    def valid(cls, v: list[str]) -> list[str]:
        return clean_skills(v)


class InteractionBody(BaseModel):
    session_id: int
    kind: Literal["view", "save"]


def _interest_out(i: Interest) -> dict:
    return {"id": i.id, "name": i.name, "group": i.group_name}


def _my_interests(db: DbSessionT, attendee: User) -> dict:
    items = attendee_interests(db, attendee.id)
    return {"attendee_id": attendee.id, "count": len(items), "min_required": MIN_INTERESTS,
            "interests": [_interest_out(i) for i in items], "skills": attendee_skills(db, attendee.id)}


# ---------- API 1: all interest topics, grouped ----------
@router.get("/interests")
def list_interests(db: DbSession, search: str | None = None):
    q = select(Interest).order_by(Interest.id)
    if search:
        q = q.where(Interest.name.ilike(f"%{search}%"))
    groups: dict[str, list] = {}
    for i in db.scalars(q):
        groups.setdefault(i.group_name, []).append({"id": i.id, "name": i.name})
    return {"groups": [{"group": g, "interests": items} for g, items in groups.items()]}


# ---------- API 2: an attendee's interests ----------
@router.get("/attendees/{attendee_id}/interests")
def get_interests(db: DbSession, attendee: InterestEditor):
    return _my_interests(db, attendee)


# ---------- API 3: save the whole selection (modal "Save") ----------
@router.put("/attendees/{attendee_id}/interests")
def save_interests(body: InterestListBody, db: DbSession, attendee: InterestEditor):
    ids = set(body.interest_ids)
    if len(ids) < MIN_INTERESTS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Choose at least {MIN_INTERESTS} topics.")
    found = set(db.scalars(select(Interest.id).where(Interest.id.in_(ids))))
    if found != ids:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unknown interest ids: {sorted(ids - found)}")
    db.execute(delete(AttendeeInterest).where(AttendeeInterest.user_id == attendee.id))
    db.add_all(AttendeeInterest(user_id=attendee.id, interest_id=i) for i in ids)
    db.commit()
    emit(DomainEvent.INTERESTS_UPDATED, attendee_id=attendee.id, interest_ids=sorted(ids))
    return _my_interests(db, attendee)


# ---------- API 4: add one interest ----------
@router.post("/attendees/{attendee_id}/interests", status_code=201)
def add_interest(body: InterestBody, db: DbSession, attendee: InterestEditor):
    if not db.get(Interest, body.interest_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Interest not found")
    if db.get(AttendeeInterest, (attendee.id, body.interest_id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Interest already added")
    db.add(AttendeeInterest(user_id=attendee.id, interest_id=body.interest_id))
    db.commit()
    emit(DomainEvent.INTERESTS_UPDATED, attendee_id=attendee.id, added=body.interest_id)
    return _my_interests(db, attendee)


# ---------- API 5: remove one interest ----------
@router.delete("/attendees/{attendee_id}/interests/{interest_id}")
def remove_interest(interest_id: int, db: DbSession, attendee: InterestEditor):
    link = db.get(AttendeeInterest, (attendee.id, interest_id))
    if not link:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This interest is not in your list")
    if len(attendee_interests(db, attendee.id)) <= MIN_INTERESTS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            f"Keep at least {MIN_INTERESTS} interests - add another one before removing this")
    db.delete(link)
    db.commit()
    emit(DomainEvent.INTERESTS_UPDATED, attendee_id=attendee.id, removed=interest_id)
    return _my_interests(db, attendee)


# ---------- skills (part of the attendee's selection; shared with Feature 3) ----------
@router.put("/attendees/{attendee_id}/skills")
def save_skills(body: SkillsBody, db: DbSession, attendee: InterestEditor):
    profile = db.get(NetworkingProfile, attendee.id) or NetworkingProfile(user_id=attendee.id, opted_in=False)
    profile.skills = body.skills
    db.add(profile)
    db.commit()
    emit(DomainEvent.INTERESTS_UPDATED, attendee_id=attendee.id, skills=body.skills)
    return _my_interests(db, attendee)


# ---------- API 6: record a view or save ----------
@router.post("/attendees/{attendee_id}/interactions", status_code=201)
def record_interaction(body: InteractionBody, db: DbSession, attendee: InterestEditor):
    if not db.get(Session, body.session_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
    if body.kind == "save":
        existing = db.scalar(select(Interaction).where(Interaction.user_id == attendee.id,
                                                       Interaction.session_id == body.session_id,
                                                       Interaction.kind == "save"))
        if existing:
            return {"message": "already saved", "interaction_id": existing.id}
    row = Interaction(user_id=attendee.id, session_id=body.session_id, kind=body.kind)
    db.add(row)
    db.commit()
    emit(DomainEvent.INTERACTION_RECORDED, attendee_id=attendee.id, session_id=body.session_id, kind=body.kind)
    return {"message": f"{body.kind} recorded", "interaction_id": row.id}


def _recommendation(r: ScoredSession, registered: int, total_interests: int) -> dict:
    return {**session_card(r.session, registered), "match_score": r.score,
            "score_breakdown": r.breakdown(), "score_explained": r.explained(), "matched_interests": r.matched,
            "matched_skills": r.matched_skills,
            "why": short_reason(r), "why_long": long_reason(r, total_interests)}


def registered_session_ids(db: DbSessionT, attendee_id: int) -> set[int]:
    return {r for (r,) in db.execute(select(SessionRegistration.session_id).where(
        SessionRegistration.attendee_id == attendee_id, SessionRegistration.status == "confirmed"))}


def open_for_registration(db: DbSessionT, sessions: list[Session]) -> list[Session]:
    """Sessions that still have a free seat: a full session is closed and is not recommended."""
    counts = registered_counts(db, [s.id for s in sessions])
    return [s for s in sessions if counts.get(s.id, 0) < s.capacity]


def recommendation_cards(db: DbSessionT, scored: list[ScoredSession], registered_ids: set[int],
                         total_interests: int) -> list[dict]:
    """Feature 1 cards for scored sessions, each flagged with the registered sessions it clashes
    with (you could not attend both). Shared by Discover and the Feature 4 dashboard."""
    counts = registered_counts(db, [r.session.id for r in scored])
    booked = list(db.scalars(select(Session).where(Session.id.in_(registered_ids),
                                                   Session.status != SessionStatus.CANCELLED)))
    cards = []
    for r in scored:
        card = _recommendation(r, counts.get(r.session.id, 0), total_interests)
        card["clashes_with"] = [{"session_id": x.id, "title": x.title} for x in booked
                                if x.starts_at < r.session.ends_at and r.session.starts_at < x.ends_at]
        cards.append(card)
    return cards


def _event_label(sessions: list[Session]) -> dict | None:
    events = {s.event_id: s.event for s in sessions}
    if len(events) != 1:
        return None
    e = next(iter(events.values()))
    tz = ZoneInfo(e.timezone)
    days = (e.ends_at.astimezone(tz).date() - e.starts_at.astimezone(tz).date()).days + 1
    return {"id": e.id, "title": e.title, "days": days}


# ---------- API 7: ranked recommendations (Discover screen) ----------
@router.get("/attendees/{attendee_id}/recommendations")
def get_recommendations(
    db: DbSession, attendee: RecommendationViewer,
    event_id: int | None = None,
    type: str | None = None,
    day: Annotated[int | None, Query(ge=1)] = None,
    q: str | None = None,
    sort: Literal["best_match", "time", "popular"] = "best_match",
    limit: Annotated[int, Query(ge=1, le=100)] = 6,
):
    interests = attendee_interests(db, attendee.id)
    candidates = bookable_sessions(db, event_id)
    base = {"attendee": {"id": attendee.id, "name": attendee.name}, "event": _event_label(candidates),
            "min_interests": MIN_INTERESTS, "interests": [_interest_out(i) for i in interests],
            "skills": attendee_skills(db, attendee.id)}

    if len(interests) == 0:
        # Empty profile still gets useful results (popular + featured).
        return {**base, "has_interests": False,
                "popular": discover(db, "popular", 3, event_id)["sessions"],
                "featured": discover(db, "featured", 3, event_id)["sessions"]}

    mine = registered_session_ids(db, attendee.id)
    candidates = open_for_registration(db, [s for s in candidates if s.id not in mine])   # skip registered + full
    if day:
        candidates = [s for s in candidates if event_day(s) == day]
    if q:
        candidates = [s for s in candidates if q.lower() in s.title.lower()]

    scored = score_sessions(db, attendee.id, candidates)
    counts_by_type: dict[str, int] = {}
    for r in scored:
        counts_by_type[r.session.session_type] = counts_by_type.get(r.session.session_type, 0) + 1
    if type:
        scored = [r for r in scored if r.session.session_type.lower() == type.lower()]

    cards = recommendation_cards(db, scored, mine, len(interests))
    best, rest = (cards[0], cards[1:]) if cards else (None, [])
    if sort == "time":
        rest.sort(key=lambda c: c["starts_at"])
    elif sort == "popular":
        rest.sort(key=lambda c: -c["registered"])

    return {**base, "has_interests": True, "total_matches": sum(counts_by_type.values()),
            "counts_by_type": counts_by_type, "best_match": best,
            "total_recommendations": len(rest), "recommendations": rest[:limit]}


# ---------- API 8: popular / featured sessions ----------
@router.get("/sessions/discover")
def discover_sessions(db: DbSession, section: Literal["popular", "featured"] = "popular",
                      limit: Annotated[int, Query(ge=1, le=50)] = 3, event_id: int | None = None):
    return discover(db, section, limit, event_id)


def discover(db: DbSessionT, section: str, limit: int, event_id: int | None = None) -> dict:
    sessions = bookable_sessions(db, event_id)
    counts = registered_counts(db, [s.id for s in sessions])
    recent = recent_registration_counts(db)
    if section == "featured":
        picked = [s for s in sessions if s.is_featured][:limit]
    else:
        # Only sessions people actually registered for can be "popular"; ties go to
        # the most recent sign-ups, then the earliest session.
        registered = [s for s in sessions if counts.get(s.id, 0) > 0]
        picked = sorted(registered, key=lambda s: (-counts[s.id], -recent.get(s.id, 0), s.starts_at, s.id))[:limit]
    out = []
    for rank, s in enumerate(picked, start=1):
        total, new = counts.get(s.id, 0), recent.get(s.id, 0)
        card = session_card(s, total)
        card["recent_registrations"] = new
        if section == "popular":
            card.update(rank=rank, badge=f"#{rank} Popular", highlight=_popularity_text(total, new))
        else:
            card.update(badge="Featured", highlight="Featured by organizers")
        out.append(card)
    return {"section": section, "sessions": out}


def _popularity_text(total: int, new_this_week: int) -> str:
    people = f"{total} {'person has' if total == 1 else 'people have'} registered"
    if 0 < new_this_week < total:
        return f"{people}, {new_this_week} this week"
    return people
