"""Module 1 / Feature 3 - AI-Powered Attendee Networking Matcher.

Opt-in only. An attendee shares a profile (headline, skills, goals) - their
Feature 1 interests are included automatically - and gets ranked matches
(cosine similarity, app/services/networking.py). They can send, accept,
decline or withdraw connection requests.

Privacy rules:
  * people who have not opted in never appear in anyone's matches;
  * you must opt in yourself to see matches;
  * email and LinkedIn are shared only once a connection is accepted.
"""
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session as DbSessionT

from app.api.deps import DbSession, attendee_in_path
from app.core.events import DomainEvent, emit
from app.models import Connection, NetworkingProfile, User
from app.models.enums import ConnectionStatus, Role
from app.services import audit
from app.services.icebreaker import icebreaker
from app.services.integrations import gemini
from app.services.networking import GOALS, clean_skills, load_people, match, match_some
from app.services.recommender import attendee_interests

router = APIRouter(prefix="/api", tags=["Feature 3 - Networking"])

Networker = Annotated[User, Depends(attendee_in_path("networking:use"))]
class ProfileBody(BaseModel):
    opted_in: bool
    headline: str | None = Field(default=None, max_length=150)
    bio: str | None = Field(default=None, max_length=1000)
    skills: list[str] = Field(default_factory=list)
    goals: list[str] = Field(default_factory=list)
    linkedin_url: str | None = Field(default=None, max_length=255)

    @field_validator("skills")
    @classmethod
    def valid_skills(cls, v: list[str]) -> list[str]:
        return clean_skills(v)

    @field_validator("goals")
    @classmethod
    def known_goals(cls, v: list[str]) -> list[str]:
        unknown = set(v) - set(GOALS)
        if unknown:
            raise ValueError(f"Unknown goals: {sorted(unknown)}")
        return [g for g in GOALS if g in v]

    @field_validator("linkedin_url")
    @classmethod
    def https_url(cls, v: str | None) -> str | None:
        v = (v or "").strip() or None
        if v and not v.startswith("https://"):
            raise ValueError("LinkedIn URL must start with https://")
        return v


class ConnectBody(BaseModel):
    addressee_id: int
    message: str | None = Field(default=None, max_length=300)


# ---------- helpers ----------
def _profile_out(db: DbSessionT, attendee: User, p: NetworkingProfile | None) -> dict:
    return {
        "attendee_id": attendee.id,
        "opted_in": bool(p and p.opted_in),
        "headline": p.headline if p else None,
        "bio": p.bio if p else None,
        "skills": (p.skills or []) if p else [],
        "goals": (p.goals or []) if p else [],
        "linkedin_url": p.linkedin_url if p else None,
        "interests": [i.name for i in attendee_interests(db, attendee.id)],   # from Feature 1
        "goal_options": GOALS,
    }


def _require_opted_in(db: DbSessionT, attendee: User) -> NetworkingProfile:
    p = db.get(NetworkingProfile, attendee.id)
    if not p or not p.opted_in:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Turn on networking in your profile to use this")
    return p


def _between(db: DbSessionT, a: int, b: int) -> Connection | None:
    return db.scalar(select(Connection).where(or_(
        and_(Connection.requester_id == a, Connection.addressee_id == b),
        and_(Connection.requester_id == b, Connection.addressee_id == a))))


def _connection_status(db: DbSessionT, me: int) -> dict[int, dict]:
    """other user id -> {status, direction, connection_id} for every connection of `me`."""
    rows = db.scalars(select(Connection).where(or_(Connection.requester_id == me, Connection.addressee_id == me)))
    out = {}
    for c in rows:
        other = c.addressee_id if c.requester_id == me else c.requester_id
        out[other] = {"status": c.status, "connection_id": c.id,
                      "direction": "outgoing" if c.requester_id == me else "incoming"}
    return out


# ---------- profile ----------
@router.get("/attendees/{attendee_id}/networking/profile")
def get_profile(db: DbSession, attendee: Networker):
    return _profile_out(db, attendee, db.get(NetworkingProfile, attendee.id))


@router.put("/attendees/{attendee_id}/networking/profile")
def save_profile(body: ProfileBody, db: DbSession, attendee: Networker):
    if body.opted_in and not body.skills and not attendee_interests(db, attendee.id):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Add at least one skill, or pick interests on Discover, so we can find matches")
    p = db.get(NetworkingProfile, attendee.id) or NetworkingProfile(user_id=attendee.id)
    was_opted_in = bool(p.opted_in)
    for field_name, value in body.model_dump().items():
        setattr(p, field_name, value)
    db.add(p)
    if was_opted_in != body.opted_in:
        audit.record(db, attendee.id, "networking.opt_in" if body.opted_in else "networking.opt_out",
                     "user", attendee.id)
    db.commit()
    emit(DomainEvent.NETWORKING_PROFILE_UPDATED, attendee_id=attendee.id, opted_in=body.opted_in)
    return _profile_out(db, attendee, p)


# ---------- matches ----------
@router.get("/attendees/{attendee_id}/networking/matches")
def get_matches(db: DbSession, attendee: Networker, limit: Annotated[int, Query(ge=1, le=50)] = 12):
    _require_opted_in(db, attendee)
    people = load_people(db)
    me = people.pop(attendee.id)
    statuses = _connection_status(db, attendee.id)
    ranked = match(me, list(people.values()))
    for r in ranked:
        r["connection"] = statuses.get(r["user_id"])
    return {"total": len(ranked), "matches": ranked[:limit], "opted_in_attendees": len(people)}


@router.get("/attendees/{attendee_id}/networking/matches/{other_id}/icebreaker")
def get_icebreaker(other_id: int, db: DbSession, attendee: Networker):
    """Why you match this person + a suggested first message (Gemini if configured, else template)."""
    _require_opted_in(db, attendee)
    people = load_people(db)                       # opted-in attendees only
    if attendee.id not in people or other_id not in people or other_id == attendee.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This attendee is not available for networking")
    me, found = match_some(db, attendee.id, [other_id])
    if other_id not in found:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "You are not matched with this attendee")
    return {"user_id": other_id, **icebreaker(me, found[other_id]), "ai_available": gemini.is_configured()}


# ---------- connections ----------
@router.get("/attendees/{attendee_id}/connections")
def list_connections(db: DbSession, attendee: Networker):
    rows = db.scalars(select(Connection).where(or_(Connection.requester_id == attendee.id,
                                                   Connection.addressee_id == attendee.id))
                      .order_by(Connection.created_at.desc())).all()
    others = {c.addressee_id if c.requester_id == attendee.id else c.requester_id for c in rows}
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(others)))} if others else {}
    profiles = {p.user_id: p for p in db.scalars(
        select(NetworkingProfile).where(NetworkingProfile.user_id.in_(others)))} if others else {}

    # Live scores (interests, skills and sessions change), not the snapshot taken at request time.
    live: dict[int, int] = {}
    if others:
        me, found = match_some(db, attendee.id, sorted(others))
        if me is not None:
            live = {uid: found[uid]["match_score"] if uid in found else 0 for uid in others}

    out = {"incoming": [], "outgoing": [], "connected": []}
    for c in rows:
        other_id = c.addressee_id if c.requester_id == attendee.id else c.requester_id
        u, p = users[other_id], profiles.get(other_id)
        stored = round(c.match_score) if c.match_score is not None else None
        item = {"connection_id": c.id, "user_id": u.id, "name": u.name,
                "headline": p.headline if p else None, "message": c.message,
                "match_score": live.get(other_id, stored),
                "requested_at": c.created_at, "responded_at": c.responded_at}
        if c.status == ConnectionStatus.ACCEPTED:
            # Contact details are shared only between accepted connections.
            out["connected"].append({**item, "email": u.email, "linkedin_url": p.linkedin_url if p else None})
        elif c.status == ConnectionStatus.PENDING:
            out["incoming" if c.addressee_id == attendee.id else "outgoing"].append(item)
    return out


@router.post("/attendees/{attendee_id}/connections", status_code=201)
def send_request(body: ConnectBody, db: DbSession, attendee: Networker):
    _require_opted_in(db, attendee)
    if body.addressee_id == attendee.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot connect with yourself")
    other = db.get(User, body.addressee_id)
    other_profile = db.get(NetworkingProfile, body.addressee_id)
    available = other and other.role == Role.ATTENDEE and other.is_active and other_profile and other_profile.opted_in
    if not available:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This attendee is not available for networking")
    existing = _between(db, attendee.id, other.id)
    if existing and existing.status == ConnectionStatus.ACCEPTED:
        raise HTTPException(status.HTTP_409_CONFLICT, "You are already connected")
    if existing and existing.status == ConnectionStatus.PENDING:
        if existing.requester_id == attendee.id:
            raise HTTPException(status.HTTP_409_CONFLICT, "Request already sent")
        raise HTTPException(status.HTTP_409_CONFLICT, f"{other.name} already sent you a request - accept it instead")

    _, found = match_some(db, attendee.id, [other.id])
    match_score = float(found[other.id]["match_score"]) if other.id in found else 0.0
    if existing:   # a declined request can be sent again
        existing.requester_id, existing.addressee_id = attendee.id, other.id
        existing.status, existing.message, existing.match_score = ConnectionStatus.PENDING, body.message, match_score
        existing.responded_at, existing.created_at = None, datetime.now(UTC)
        conn = existing
    else:
        conn = Connection(requester_id=attendee.id, addressee_id=other.id, message=body.message,
                          match_score=match_score, status=ConnectionStatus.PENDING)
        db.add(conn)
    db.commit()
    emit(DomainEvent.CONNECTION_REQUESTED, connection_id=conn.id, requester_id=attendee.id, addressee_id=other.id)
    return {"connection_id": conn.id, "status": conn.status, "match_score": round(match_score)}


def _respond(db: DbSessionT, attendee: User, connection_id: int, accept: bool) -> dict:
    conn = db.get(Connection, connection_id)
    if not conn or conn.addressee_id != attendee.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Request not found")
    if conn.status != ConnectionStatus.PENDING:
        raise HTTPException(status.HTTP_409_CONFLICT, f"This request was already {conn.status}")
    conn.status = ConnectionStatus.ACCEPTED if accept else ConnectionStatus.DECLINED
    conn.responded_at = datetime.now(UTC)
    db.commit()
    emit(DomainEvent.CONNECTION_RESPONDED, connection_id=conn.id, status=conn.status,
         requester_id=conn.requester_id, addressee_id=conn.addressee_id)
    return {"connection_id": conn.id, "status": conn.status}


@router.post("/attendees/{attendee_id}/connections/{connection_id}/accept")
def accept_request(connection_id: int, db: DbSession, attendee: Networker):
    return _respond(db, attendee, connection_id, accept=True)


@router.post("/attendees/{attendee_id}/connections/{connection_id}/decline")
def decline_request(connection_id: int, db: DbSession, attendee: Networker):
    return _respond(db, attendee, connection_id, accept=False)


@router.delete("/attendees/{attendee_id}/connections/{connection_id}", status_code=204, response_class=Response)
def remove_connection(connection_id: int, db: DbSession, attendee: Networker):
    """Withdraw a request you sent, or remove an accepted connection."""
    conn = db.get(Connection, connection_id)
    if not conn or attendee.id not in (conn.requester_id, conn.addressee_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Connection not found")
    if conn.status == ConnectionStatus.PENDING and conn.requester_id != attendee.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Decline the request instead")
    db.delete(conn)
    db.commit()
