"""Feature 4 - Dynamic Event Experience Personalization: the ordering policy.

The dashboard is assembled from other features' outputs (Feature 1 recommendations,
Feature 2 schedule and conflicts, Feature 3 matches, notices, tickets). This module
holds only the *policy* that decides which components appear and in what order, so it
can be tested on its own:

    priority = 100 * (0.50 * urgency + 0.35 * relevance + 0.15 * state)      (0-100)

  urgency    how soon it needs attention: time until a session starts or how fresh a
             notice is, using a half-life decay (1 = now, 0.5 after one half-life)
  relevance  how personal it is: your own registrations are 1, a recommendation is its
             Feature 1 match score, a networking suggestion its Feature 3 score
  state      what your situation calls for: a new user needs set-up, someone with few
             plans needs suggestions, someone with an imminent session needs a reminder

Every component carries the reasons behind its three numbers, so the order is explainable.
Components with nothing to show are left out; set-up and popular sessions are the
fallbacks when the attendee has no data yet.
"""
from dataclasses import dataclass, field
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

WEIGHTS = {"urgency": 0.50, "relevance": 0.35, "state": 0.15}

# Half-lives (hours) for urgency decay.
SESSION_HALF_LIFE = 12          # a registered session 12 h away is half as urgent as one starting now
SUGGESTION_HALF_LIFE = 48       # recommended sessions: sooner ones matter more, but slowly
NOTICE_HALF_LIFE = 48           # a notice is half as urgent two days after it was posted
REMINDER_WINDOW_HOURS = 24      # reminders appear for registered sessions starting within a day
NOTICE_MAX_AGE_DAYS = 14        # general notices (not tied to an event) are dropped after two weeks

# Optional categories an attendee can switch off. Changes to sessions or events you are
# registered for (moved, cancelled, withdrawn) are always delivered: missing them would
# send you to the wrong room, so they are not a preference.
PREFERENCES = {
    "reminders": "Reminders on my dashboard for registered sessions starting within 24 hours",
    "announcements": "Announcements from organizers of events I registered for",
    "networking": "Networking: connection requests, acceptances and match suggestions",
    "recommendations": "Recommended sessions on my dashboard",
}
ALWAYS_ON = "Changes to sessions and events you registered for (moved, cancelled, withdrawn)"

# Which preference a notification kind belongs to (None = always delivered).
KIND_CATEGORY = {
    "event.announcement": "announcements",
    "connection.requested": "networking",
    "connection.accepted": "networking",
}


def preferences(stored: dict | None) -> dict[str, bool]:
    """Effective preferences: defaults (all on) overlaid with what the user saved."""
    stored = stored or {}
    return {k: bool(stored.get(k, True)) for k in PREFERENCES}


def wants(stored: dict | None, kind: str) -> bool:
    """Whether a user with `stored` preferences should receive a notification of `kind`."""
    category = KIND_CATEGORY.get(kind)
    return category is None or preferences(stored)[category]


def hours_until(when: datetime, now: datetime) -> float:
    return (when - now).total_seconds() / 3600


def decay(hours: float, half_life: float) -> float:
    """1.0 at (or before) zero hours, halving every `half_life` hours."""
    return 1.0 if hours <= 0 else 0.5 ** (hours / half_life)


def clamp(x: float) -> float:
    return max(0.0, min(1.0, x))


@dataclass
class Component:
    key: str
    title: str
    urgency: float
    relevance: float
    state: float
    reasons: list[str] = field(default_factory=list)
    data: dict = field(default_factory=dict)

    @property
    def factors(self) -> dict[str, float]:
        """The three factors as shown to the user (0-1, 3 decimals); priority uses exactly these."""
        return {"urgency": round(clamp(self.urgency), 3), "relevance": round(clamp(self.relevance), 3),
                "state": round(clamp(self.state), 3)}

    @property
    def priority(self) -> float:
        """Exact decimal arithmetic with half-up rounding, so anyone recomputing it from the
        shown factors gets the same number (no float rounding surprises)."""
        f = self.factors
        total = sum(Decimal(str(WEIGHTS[k])) * Decimal(str(f[k])) for k in WEIGHTS) * 100
        return float(total.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))

    def out(self) -> dict:
        return {"key": self.key, "title": self.title, "priority": self.priority, "factors": self.factors,
                "reasons": self.reasons, **self.data}


# Stable tie-break when two components score exactly the same.
TIE_ORDER = ["up_next", "action_needed", "notices", "get_started", "my_events", "recommended", "networking",
             "popular"]


def order(components: list[Component]) -> list[Component]:
    rank = {k: i for i, k in enumerate(TIE_ORDER)}
    return sorted(components, key=lambda c: (-c.priority, rank.get(c.key, len(rank))))


def until_text(minutes: float) -> str:
    """'now', 'in 25 min', 'in 3 h 10 min', 'in 2 days'. Rounds first, so 59.9 minutes reads 'in 1 h'."""
    total = round(minutes)
    if total <= 0:
        return "now"
    if total < 60:
        return f"in {total} min"
    if total < 24 * 60:
        h, m = divmod(total, 60)
        return f"in {h} h" + (f" {m} min" if m else "")
    days = round(total / (24 * 60))
    return f"in {days} day{'s' if days != 1 else ''}"
