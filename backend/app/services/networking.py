"""Feature 3 - attendee networking matcher.

Each opted-in attendee becomes a vector over three kinds of features:
    interest:<id>   their Feature 1 interests          (weight 1.0)
    skill:<name>    skills they list                    (weight 1.0)
    goal:<name>     networking goals they share         (weight 0.6)
Similarity is the cosine of the two vectors (scikit-learn).

Their free text (headline + bio) is also compared: TF-IDF vectors (unigrams and
bigrams, English stop words removed) and cosine similarity, so two people who
both write "computer vision for medical imaging" match even with no shared tags.

    match = 0.60 * profile cosine + 0.15 * text (TF-IDF) cosine
          + 0.15 * complementary goals + 0.10 * shared sessions

  complementary goals  one wants a mentor and the other mentors, one hires and
                       the other looks for a job, ... (1 if any pair, else 0)
  shared sessions      sessions both have registered for or saved (Feature 2),
                       not cancelled, counted up to 2

Everything returned is explainable: which interests, skills, goals, key phrases
and sessions the two people share.
"""
from dataclasses import dataclass, field

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import AttendeeInterest, Interest, NetworkingProfile, ScheduleItem, Session, SessionRegistration, User
from app.models.enums import Role, SessionStatus

GOALS = [
    "Find a mentor", "Mentor others", "Find teammates", "Find a job or internship", "Hire talent",
    "Find research collaborators", "Share my research", "Learn new skills", "Start a startup",
]
# Pairs of goals that complement each other (order does not matter).
COMPLEMENTS = [
    ("Find a mentor", "Mentor others"),
    ("Find a job or internship", "Hire talent"),
    ("Find research collaborators", "Share my research"),
    ("Start a startup", "Find teammates"),
]
FEATURE_WEIGHTS = {"interest": 1.0, "skill": 1.0, "goal": 0.6}
SCORE_WEIGHTS = {"similarity": 0.60, "text": 0.15, "complement": 0.15, "sessions": 0.10}
MAX_SHARED_TERMS = 4
SHARED_SESSIONS_CAP = 2


MAX_SKILLS = 15


def norm_skill(skill: str) -> str:
    return " ".join(skill.split()).lower()


def clean_skills(skills: list[str]) -> list[str]:
    """Trim, de-duplicate (case-insensitive) and validate a skill list. Shared by
    Feature 1 (skills in the interest picker) and Feature 3 (networking profile)."""
    out, seen = [], set()
    for raw in skills:
        skill = " ".join(raw.split())
        if not skill:
            continue
        if len(skill) > 40:
            raise ValueError("Each skill must be at most 40 characters")
        if norm_skill(skill) not in seen:
            seen.add(norm_skill(skill))
            out.append(skill)
    if len(out) > MAX_SKILLS:
        raise ValueError(f"Add at most {MAX_SKILLS} skills")
    return out


@dataclass
class Person:
    user: User
    profile: NetworkingProfile
    interests: dict[int, str] = field(default_factory=dict)     # id -> name
    sessions: dict[int, str] = field(default_factory=dict)      # id -> title

    @property
    def skills(self) -> dict[str, str]:                         # normalised -> as written
        return {norm_skill(s): s for s in (self.profile.skills or [])}

    @property
    def goals(self) -> set[str]:
        return set(self.profile.goals or [])

    def features(self) -> dict[str, float]:
        f = {f"interest:{i}": FEATURE_WEIGHTS["interest"] for i in self.interests}
        f.update({f"skill:{k}": FEATURE_WEIGHTS["skill"] for k in self.skills})
        f.update({f"goal:{g}": FEATURE_WEIGHTS["goal"] for g in self.goals})
        return f


def load_people(db: DbSession, user_ids: list[int] | None = None) -> dict[int, Person]:
    """Opted-in, active attendees (or the given ids) with interests and sessions."""
    q = (select(User, NetworkingProfile).join(NetworkingProfile, NetworkingProfile.user_id == User.id)
         .where(User.role == Role.ATTENDEE, User.is_active.is_(True)))
    q = q.where(User.id.in_(user_ids)) if user_ids is not None else q.where(NetworkingProfile.opted_in.is_(True))
    people = {u.id: Person(user=u, profile=p) for u, p in db.execute(q).all()}
    if not people:
        return people
    ids = list(people)
    for uid, iid, name in db.execute(
            select(AttendeeInterest.user_id, Interest.id, Interest.name)
            .join(Interest, Interest.id == AttendeeInterest.interest_id).where(AttendeeInterest.user_id.in_(ids))):
        people[uid].interests[iid] = name
    # Feature 2 link: sessions saved to the schedule or registered for (a cancelled session is not shared).
    for uid, sid, title in db.execute(
            select(ScheduleItem.attendee_id, Session.id, Session.title)
            .join(Session, Session.id == ScheduleItem.session_id)
            .where(ScheduleItem.attendee_id.in_(ids), Session.status != SessionStatus.CANCELLED)):
        people[uid].sessions[sid] = title
    for uid, sid, title in db.execute(
            select(SessionRegistration.attendee_id, Session.id, Session.title)
            .join(Session, Session.id == SessionRegistration.session_id)
            .where(SessionRegistration.attendee_id.in_(ids), SessionRegistration.status == "confirmed",
                   Session.status != SessionStatus.CANCELLED)):
        people[uid].sessions[sid] = title
    return people


def match_some(db: DbSession, me_id: int, other_ids: list[int]) -> tuple[Person | None, dict[int, dict]]:
    """Scores of `me_id` with specific people (even ones who opted out since), computed exactly
    as on the matches screen: text weights come from the whole opted-in pool."""
    pool = load_people(db)
    wanted = {*other_ids, me_id}
    people = {**pool, **load_people(db, [i for i in wanted if i not in pool])}
    me = people.get(me_id)
    if me is None:
        return None, {}
    corpus = [p for uid, p in pool.items() if uid != me_id]
    others = [people[i] for i in other_ids if i in people and i != me_id]
    return me, {m["user_id"]: m for m in match(me, others, corpus)}


def _complements(mine: set[str], theirs: set[str]) -> list[str]:
    out = []
    for a, b in COMPLEMENTS:
        if a in mine and b in theirs:
            out.append(f"You want to “{a.lower()}”, they want to “{b.lower()}”")
        elif b in mine and a in theirs:
            out.append(f"You want to “{b.lower()}”, they want to “{a.lower()}”")
    return out


def profile_text(p: Person) -> str:
    return " ".join(x.strip() for x in (p.profile.headline, p.profile.bio) if x and x.strip())


def text_similarity(me: Person, others: list[Person],
                    corpus: list[Person] | None = None) -> tuple[list[float], list[list[str]]]:
    """TF-IDF cosine similarity of headline+bio, and the key phrases both people use.

    Word weights (IDF) are learned from `corpus` (default: `others`). Callers pass the whole
    opted-in pool so a pair gets the same score on every screen, whoever else is compared."""
    empty = ([0.0] * len(others), [[] for _ in others])
    texts = [profile_text(me)] + [profile_text(o) for o in others]
    if not texts[0] or not any(texts[1:]):
        return empty
    pool = {id(p): p for p in [me, *(corpus if corpus is not None else others), *others]}
    vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True)
    try:
        vectorizer.fit([profile_text(p) for p in pool.values()])
        matrix = vectorizer.transform(texts)
    except ValueError:            # only stop words / no usable vocabulary
        return empty
    sims = cosine_similarity(matrix[0], matrix[1:])[0]
    terms = vectorizer.get_feature_names_out()
    mine = matrix[0].toarray()[0]
    shared: list[list[str]] = []
    for i in range(len(others)):
        weight = mine * matrix[i + 1].toarray()[0]
        top = [terms[j] for j in weight.argsort()[::-1][:12] if weight[j] > 0]
        phrases = [t for t in top if " " in t]
        # prefer phrases; keep a single word only if it is not already inside a chosen phrase
        words = [t for t in top if " " not in t and not any(t in ph.split() for ph in phrases)]
        shared.append((phrases + words)[:MAX_SHARED_TERMS])
    return [float(x) for x in sims], shared


def match(me: Person, others: list[Person], corpus: list[Person] | None = None) -> list[dict]:
    """Ranked, explained matches for `me` among `others` (best first, score > 0 only).
    `corpus` is the population text weights are learned from (see text_similarity)."""
    if not others:
        return []
    vocab = sorted(set(me.features()).union(*(o.features() for o in others))) or ["_none"]
    index = {k: i for i, k in enumerate(vocab)}

    def vector(p: Person) -> np.ndarray:
        v = np.zeros(len(vocab))
        for k, w in p.features().items():
            v[index[k]] = w
        return v

    sims = cosine_similarity(vector(me).reshape(1, -1), np.vstack([vector(o) for o in others]))[0]
    text_sims, shared_terms = text_similarity(me, others, corpus)
    results = []
    for other, sim, tsim, terms in zip(others, sims, text_sims, shared_terms, strict=True):
        complements = _complements(me.goals, other.goals)
        shared_sessions = sorted(set(me.sessions) & set(other.sessions))
        score = (SCORE_WEIGHTS["similarity"] * float(sim)
                 + SCORE_WEIGHTS["text"] * tsim
                 + SCORE_WEIGHTS["complement"] * (1.0 if complements else 0.0)
                 + SCORE_WEIGHTS["sessions"] * min(len(shared_sessions), SHARED_SESSIONS_CAP) / SHARED_SESSIONS_CAP)
        if score <= 0:
            continue
        my_skills, their_skills = me.skills, other.skills
        results.append({
            "user_id": other.user.id,
            "name": other.user.name,
            "headline": other.profile.headline,
            "bio": other.profile.bio,
            "skills": other.profile.skills or [],
            "goals": other.profile.goals or [],
            "interests": sorted(other.interests.values()),
            "match_score": round(100 * score),
            "similarity": round(100 * float(sim)),
            "text_similarity": round(100 * tsim),
            "shared_terms": terms,
            "shared_interests": sorted(other.interests[i] for i in set(me.interests) & set(other.interests)),
            "shared_skills": sorted(their_skills[k] for k in set(my_skills) & set(their_skills)),
            "shared_goals": sorted(me.goals & other.goals),
            "complementary_goals": complements,
            "shared_sessions": [{"session_id": s, "title": other.sessions[s]} for s in shared_sessions],
        })
    results.sort(key=lambda r: (-r["match_score"], r["name"]))
    return results
