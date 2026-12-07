"""Feature 2 - weighted interval scheduling.

Given the sessions an attendee wants (each with a weight = Feature 1 match
score), choose the subset with no time overlaps whose total weight is
maximal. Classic O(n log n) dynamic programme:

    sort by end time;  p(j) = last slot that ends (plus gap) before j starts
    best[j] = max(best[j-1], weight[j] + best[p(j)])

Registered sessions are *locked*: they get a huge bonus weight so the optimum
always keeps as many of them as possible, and free sessions fill around them.
Pure functions only - no database - so they are easy to test and reuse
(Feature 10 can use them to re-plan after a disruption).
"""
from bisect import bisect_right
from dataclasses import dataclass
from datetime import datetime, timedelta

LOCK_BONUS = 1_000_000.0


@dataclass(frozen=True)
class Slot:
    key: int                  # session id
    start: datetime
    end: datetime
    weight: float
    locked: bool = False


def overlaps(a: Slot, b: Slot, gap: timedelta = timedelta(0)) -> bool:
    """True if a and b cannot both be attended (with `gap` minutes between them)."""
    return a.start < b.end + gap and b.start < a.end + gap


def find_conflicts(slots: list[Slot], gap: timedelta = timedelta(0)) -> dict[int, list[int]]:
    """{session id: [ids it overlaps with]} for every slot that has a conflict."""
    out: dict[int, list[int]] = {}
    ordered = sorted(slots, key=lambda s: s.start)
    for i, a in enumerate(ordered):
        for b in ordered[i + 1:]:
            if b.start >= a.end + gap:
                break                      # sorted by start: nothing later can overlap a
            if overlaps(a, b, gap):
                out.setdefault(a.key, []).append(b.key)
                out.setdefault(b.key, []).append(a.key)
    return out


def weighted_interval_schedule(slots: list[Slot], gap: timedelta = timedelta(0)) -> list[Slot]:
    """Maximum-weight set of mutually compatible slots, returned in time order."""
    if not slots:
        return []
    items = sorted(slots, key=lambda s: (s.end, s.start))
    n = len(items)
    weights = [s.weight + (LOCK_BONUS if s.locked else 0.0) for s in items]
    # A slot i is compatible before j when i.end + gap <= j.start.
    ready = [s.end + gap for s in items]
    prev = [bisect_right(ready, items[j].start, 0, j) - 1 for j in range(n)]

    best = [0.0] * (n + 1)          # best[j+1] = optimum over items[0..j]
    for j in range(n):
        take = weights[j] + best[prev[j] + 1]
        best[j + 1] = max(best[j], take)

    chosen, j = [], n - 1
    while j >= 0:
        if weights[j] + best[prev[j] + 1] >= best[j]:   # taking j is optimal
            chosen.append(items[j])
            j = prev[j]
        else:
            j -= 1
    return sorted(chosen, key=lambda s: s.start)
