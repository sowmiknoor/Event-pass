"""Feature 3 - icebreakers: why two attendees match, and a suggested first message.

Uses the Gemini API when GEMINI_API_KEY is set; otherwise (or if Gemini fails or
returns something unusable) a template built from the same shared facts.

The *ranking* never depends on Gemini - it stays with the deterministic
scikit-learn matcher (services/networking.py). Gemini only writes the words.

Privacy: Gemini receives only public profile fields (first names, headline,
skills, goals, shared interests/terms/sessions). Never emails, phone numbers,
LinkedIn URLs or bios of people who have not connected.
"""
import hashlib
import json
import logging

import httpx

from app.services.integrations import gemini
from app.services.networking import Person

log = logging.getLogger("eventpass.icebreaker")
OPENER_MAX = 300                     # connection note limit
_cache: dict[str, dict] = {}         # identical inputs -> same Gemini answer (saves API calls)
_CACHE_MAX = 500

SYSTEM = (
    "You help attendees of a university tech event start professional conversations. "
    "Use ONLY the facts given. Never invent details (no made-up projects, companies or events). "
    "Be warm, specific and concise. Reply as JSON with keys 'why' and 'opener'."
)


def first_name(name: str) -> str:
    return name.split()[0] if name else "there"


def _facts(me: Person, m: dict) -> dict:
    return {
        "me": {"first_name": first_name(me.user.name), "headline": me.profile.headline,
               "goals": me.profile.goals or [], "skills": me.profile.skills or []},
        "them": {"first_name": first_name(m["name"]), "headline": m["headline"],
                 "goals": m["goals"], "skills": m["skills"]},
        "shared_interests": m["shared_interests"],
        "shared_skills": m["shared_skills"],
        "shared_goals": m["shared_goals"],
        "complementary_goals": m["complementary_goals"],
        "shared_topics_in_bios": m.get("shared_terms", []),
        "sessions_both_attend": [s["title"] for s in m["shared_sessions"]],
        "match_score_percent": m["match_score"],
    }


def _join(items: list[str]) -> str:
    items = [i for i in items if i]
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def template_icebreaker(me: Person, m: dict) -> dict:
    """Deterministic fallback built only from real shared facts."""
    them = first_name(m["name"])
    reasons = []
    if m["shared_interests"]:
        reasons.append(f"you share an interest in {_join(m['shared_interests'][:3])}")
    if m["shared_skills"]:
        reasons.append(f"you both work with {_join(m['shared_skills'][:2])}")
    if m.get("shared_terms"):
        reasons.append(f"your profiles both mention {_join(m['shared_terms'][:2])}")
    if m["complementary_goals"]:
        reasons.append(m["complementary_goals"][0][0].lower() + m["complementary_goals"][0][1:])
    if m["shared_sessions"]:
        reasons.append(f"you're both attending “{m['shared_sessions'][0]['title']}”")
    why = (f"You and {them} match because " + _join(reasons) + ".") if reasons else \
        f"You and {them} have overlapping profiles."

    if m["shared_sessions"]:
        hook = f"I saw we're both going to “{m['shared_sessions'][0]['title']}”"
    elif m["shared_interests"]:
        hook = f"I noticed we're both into {_join(m['shared_interests'][:2])}"
    elif m.get("shared_terms"):
        hook = f"I noticed we both work on {m['shared_terms'][0]}"
    elif m["shared_skills"]:
        hook = f"I saw you also use {m['shared_skills'][0]}"
    else:
        hook = "Your profile caught my eye"
    ask = "would you be up for a quick chat at the event?"
    if any("mentor" in g.lower() for g in m["complementary_goals"]):
        ask = "would you be open to sharing some advice at the event?"
    opener = f"Hi {them}! {hook} - {ask}"
    return {"why": why, "opener": opener[:OPENER_MAX], "source": "template"}


def _key(facts: dict) -> str:
    return hashlib.sha256(json.dumps(facts, sort_keys=True).encode()).hexdigest()


def gemini_icebreaker(me: Person, m: dict) -> dict | None:
    """Gemini-written icebreaker, or None if not configured / failed / unusable."""
    if not gemini.is_configured():
        return None
    facts = _facts(me, m)
    key = _key(facts)
    if key in _cache:
        return _cache[key]
    prompt = (
        "Two attendees were matched by our recommender. Facts (JSON):\n"
        f"{json.dumps(facts, ensure_ascii=False)}\n\n"
        f"Write 'why': one or two sentences to {facts['me']['first_name']} explaining why they match "
        f"{facts['them']['first_name']}. Write 'opener': a friendly first message from "
        f"{facts['me']['first_name']} to {facts['them']['first_name']}, under 250 characters, "
        "mentioning one concrete shared thing and ending with a light question."
    )
    try:
        raw = gemini.generate_text(prompt, SYSTEM, json_mode=True, max_tokens=300)
        data = json.loads(raw or "")
        if isinstance(data, list) and data:          # some models wrap the object in a list
            data = data[0]
        why, opener = str(data["why"]).strip(), str(data["opener"]).strip()
        if not why or not opener:
            raise ValueError("empty fields")
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        log.warning("Gemini icebreaker failed, using template: %s", exc)
        return None
    result = {"why": why, "opener": opener[:OPENER_MAX], "source": "gemini"}
    if len(_cache) >= _CACHE_MAX:
        _cache.clear()
    _cache[key] = result
    return result


def icebreaker(me: Person, m: dict) -> dict:
    return gemini_icebreaker(me, m) or template_icebreaker(me, m)
