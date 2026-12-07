"""Feature 1 scoring - weighted interest matching.

    match = 0.5 * interest_match + 0.3 * topic_area + 0.2 * views_saves   (0-100)

Every part is a plain share that the explanation states in words, and the total is
computed from the rounded parts, so "0.5 x 67 + 0.3 x 100 + 0.2 x 92 = 82" is exact:

  interest_match  your interests that the session covers / your interests
                  ("2 of your 3 interests" = 67%), plus 15% for each of your skills the
                  session uses (named in its title, description or tags), capped at 100
  topic_area      the session's topics that lie in your interest areas / its topics
                  ("2 of its 2 topics are in your areas"); a session without tags counts
                  its category label instead. Reported as "category" in the breakdown.
  views_saves     your activity on the session's topics: each distinct session you
                  viewed gives its tags 1 pt, each one you saved or registered for 3 pts
                  (opening the same session again adds nothing). A topic is full at
                  6 pts; the score is the average over the session's topics.

`score_sessions` is deliberately free of HTTP concerns so other features can
reuse it: Feature 2 uses the score as the weight in weighted interval
scheduling, Feature 4 shows it on the dashboard, Feature 10 ranks replacement
sessions with it.
"""
import re
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import (
    AttendeeInterest,
    Interaction,
    Interest,
    NetworkingProfile,
    Session,
    SessionRegistration,
    SessionTag,
)

WEIGHTS = {"interest": 0.5, "category": 0.3, "activity": 0.2}
MIN_INTERESTS = 3
VIEW_POINTS, SAVE_POINTS, TAG_FULL_POINTS = 1, 3, 6
SKILL_BONUS = 0.15


@dataclass
class ScoredSession:
    session: Session
    score: int
    interest_match: int
    category: int
    views_saves: int
    matched: list[str] = field(default_factory=list)
    matched_skills: list[str] = field(default_factory=list)
    saved_similar: int = 0
    total_interests: int = 0
    area_hits: int = 0
    area_total: int = 0
    activity_detail: list[dict] = field(default_factory=list)

    def breakdown(self) -> dict:
        return {"interest_match": self.interest_match, "category": self.category,
                "views_saves": self.views_saves}

    def explained(self) -> dict:
        """The calculation in words and numbers, so the percentage can be checked by hand."""
        interest = f"{len(self.matched)} of your {self.total_interests} interests"
        if self.matched_skills:
            n = len(self.matched_skills)
            interest += f" + {n} skill{'s' if n > 1 else ''} you have (+{round(100 * SKILL_BONUS * n)}%)"
        area = (f"{self.area_hits} of its {self.area_total} topic{'s' if self.area_total != 1 else ''} "
                "are in your interest areas") if self.area_total else "no topics tagged"
        return {
            "interest_match": interest,
            "category": area,
            "views_saves": ", ".join(f"{d['topic']} {d['points']}/{TAG_FULL_POINTS} pts" for d in self.activity_detail)
                           or "no views, saves or registrations on its topics yet",
            "formula": (f"0.5 × {self.interest_match} + 0.3 × {self.category} + 0.2 × {self.views_saves}"
                        f" = {self.score}"),
        }


def attendee_interests(db: DbSession, attendee_id: int) -> list[Interest]:
    return list(db.scalars(
        select(Interest).join(AttendeeInterest, AttendeeInterest.interest_id == Interest.id)
        .where(AttendeeInterest.user_id == attendee_id).order_by(Interest.id)))


def attendee_skills(db: DbSession, attendee_id: int) -> list[str]:
    """Skills the attendee listed (stored once, shared with the Feature 3 profile)."""
    profile = db.get(NetworkingProfile, attendee_id)
    return list(profile.skills or []) if profile else []


def _uses_skill(skill: str, text: str) -> bool:
    # Whole-phrase match that also works for skills like "C++" or "UI/UX".
    return re.search(rf"(?<!\w){re.escape(skill.lower())}(?!\w)", text) is not None


def _pct(x: float) -> Decimal:
    """A 0-1 share as a whole percentage, rounded half up (67% for 2/3)."""
    return (Decimal(str(x)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def _activity(db: DbSession, attendee_id: int) -> tuple[dict[int, int], dict[int, set[int]]]:
    """Returns (points per interest tag, {saved session id: its tag ids}).

    Each session counts once: SAVE_POINTS if the attendee saved or registered for it, else
    VIEW_POINTS if they viewed it. Re-opening the same session does not add more points.
    Only real saves count as "saved" for the "you saved N similar sessions" explanation."""
    kinds: dict[int, str] = {}
    for session_id, kind in db.execute(
            select(Interaction.session_id, Interaction.kind).where(Interaction.user_id == attendee_id)
            .distinct()):
        if kind == "save" or session_id not in kinds:
            kinds[session_id] = kind
    for (session_id,) in db.execute(select(SessionRegistration.session_id).where(
            SessionRegistration.attendee_id == attendee_id, SessionRegistration.status == "confirmed")):
        if kinds.get(session_id) != "save":
            kinds[session_id] = "registered"
    if not kinds:
        return {}, {}
    points: dict[int, int] = {}
    saved: dict[int, set[int]] = {}
    for session_id, tag_id in db.execute(
            select(SessionTag.session_id, SessionTag.interest_id).where(SessionTag.session_id.in_(kinds))):
        kind = kinds[session_id]
        points[tag_id] = points.get(tag_id, 0) + (SAVE_POINTS if kind in ("save", "registered") else VIEW_POINTS)
        if kind == "save":
            saved.setdefault(session_id, set()).add(tag_id)
    return points, saved


def score_sessions(db: DbSession, attendee_id: int, sessions: list[Session],
                   *, include_unmatched: bool = False) -> list[ScoredSession]:
    """Score `sessions` for one attendee, best first. Sessions sharing no tag
    with the attendee's interests are dropped unless include_unmatched=True."""
    interests = attendee_interests(db, attendee_id)
    if not interests:
        return []
    my_ids = {i.id for i in interests}
    my_areas = {i.group_name for i in interests}
    skills = attendee_skills(db, attendee_id)
    points, saved = _activity(db, attendee_id)

    results = []
    for s in sessions:
        tag_ids = {t.id for t in s.tags}
        matched = [t.name for t in s.tags if t.id in my_ids]
        text = " ".join([s.title, s.description or "", *(t.name for t in s.tags)]).lower()
        matched_skills = [k for k in skills if _uses_skill(k, text)]
        if not matched and not matched_skills and not include_unmatched:
            continue
        interest = min(1.0, len(matched) / len(my_ids) + SKILL_BONUS * len(matched_skills))
        if s.tags:
            area_total = len(s.tags)
            area_hits = sum(1 for t in s.tags if t.group_name in my_areas)
        else:                                   # untagged session: its category label decides
            area_total, area_hits = (1, int(s.category in my_areas)) if s.category else (0, 0)
        category = area_hits / area_total if area_total else 0.0
        detail = [{"topic": t.name, "points": min(points.get(t.id, 0), TAG_FULL_POINTS)} for t in s.tags
                  if points.get(t.id, 0)]
        activity = (sum(min(1.0, points.get(t, 0) / TAG_FULL_POINTS) for t in tag_ids) / len(tag_ids)
                    if tag_ids else 0.0)
        parts = {"interest": _pct(interest), "category": _pct(category), "activity": _pct(activity)}
        total = sum(Decimal(str(WEIGHTS[k])) * parts[k] for k in WEIGHTS)
        saved_similar = sum(1 for sid, tags in saved.items() if sid != s.id and tags & tag_ids)
        results.append(ScoredSession(
            session=s, score=int(total.quantize(Decimal("1"), rounding=ROUND_HALF_UP)),
            interest_match=int(parts["interest"]), category=int(parts["category"]),
            views_saves=int(parts["activity"]), matched=matched, matched_skills=matched_skills,
            saved_similar=saved_similar, total_interests=len(my_ids), area_hits=area_hits,
            area_total=area_total, activity_detail=detail))
    results.sort(key=lambda r: (-r.score, r.session.starts_at, r.session.id))
    return results


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _skills_phrase(skills: list[str]) -> str:
    return f"your {_join(skills[:2])} skill{'s' if len(skills) > 1 else ''}"


def short_reason(r: ScoredSession) -> str:
    """One line for the card's 'why' box."""
    if not r.matched and not r.matched_skills:
        return "Not linked to your interests yet"
    if not r.matched:
        return f"Uses {_skills_phrase(r.matched_skills)}"
    text = f"Matches your {_join(r.matched[:3])} interest{'s' if len(r.matched) > 1 else ''}"
    if r.matched_skills:
        text += f" and uses {_skills_phrase(r.matched_skills)}"
    elif r.saved_similar and len(r.matched) < 3:   # keep the card line short
        text += f", you saved {r.saved_similar} similar session{'s' if r.saved_similar > 1 else ''}"
    return text


def long_reason(r: ScoredSession, total_interests: int) -> str:
    """Sentence under 'Why recommended' on the Best Match card."""
    text = f"{len(r.matched)} of your {total_interests} interests match this session."
    if r.matched_skills:
        text += f" It uses {_skills_phrase(r.matched_skills)}."
    if r.saved_similar:
        text += f" You saved {r.saved_similar} similar session{'s' if r.saved_similar > 1 else ''}."
    return text
