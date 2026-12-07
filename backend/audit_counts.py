"""Read-only audit: every number the app shows, recomputed independently from raw tables.

    python audit_counts.py            # against DATABASE_URL (development only)

For each screen the API feeds, this script asks the API for its numbers and recomputes
the same numbers with its own SQL and its own implementation of the documented formulas
(it does not call the app's services). Any difference is printed. Nothing is written.

Checks: session seats/labels, event and organizer and admin counts, admin attendee lists,
per-user registration counts, Feature 1 recommendations (membership, every match score
and its breakdown, type counts), popular sessions, My Schedule summaries and scores,
networking match scores, notification badges, and data-integrity invariants
(capacity, duplicates, overlapping registrations, registrations on hidden events).
"""
import logging
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.core.config import settings
from app.main import app

if settings.is_production:
    sys.exit("Refusing to audit a production database through the dev auth header.")

logging.getLogger("httpx").setLevel(logging.WARNING)     # one line per request is noise here
engine = create_engine(settings.database_url)
client = TestClient(app)
NOW = datetime.now(UTC)
problems: dict[str, list[str]] = defaultdict(list)
checked: Counter = Counter()


def q(sql: str, **params):
    with engine.connect() as c:
        return c.execute(text(sql), params).all()


def get(url: str, user_id: int):
    r = client.get(url, headers={"X-User-Id": str(user_id)})
    if r.status_code != 200:
        problems["http"].append(f"GET {url} as {user_id} -> {r.status_code} {r.text[:120]}")
        return None
    return r.json()


def expect(check: str, what: str, api, truth) -> None:
    checked[check] += 1
    if api != truth:
        problems[check].append(f"{what}: API={api!r} expected={truth!r}")


# ---------------------------------------------------------------- raw facts
ADMIN = q("select id from users where role='admin' and is_active order by id limit 1")[0][0]
sessions = {r.id: r for r in q("""select s.id, s.event_id, s.title, coalesce(s.description,'') description,
    s.session_type, s.category, s.status, s.capacity, s.starts_at, s.ends_at, s.is_featured from sessions s""")}
events = {r.id: r for r in q("select * from events")}
users = {r.id: r for r in q("select id, role, is_active from users")}
org_ok = {r.user_id for r in q("""select p.user_id from organizer_profiles p join users u on u.id=p.user_id
    where p.status='approved' and u.is_active and u.role='organizer'""")}
listed_events = {e.id for e in events.values()
                 if e.status == "published" and e.approved_at is not None and e.organizer_id in org_ok}
confirmed = q("select attendee_id, session_id, created_at from session_registrations where status='confirmed'")
regs_by_session = Counter(s for _, s, _ in confirmed)
recent_by_session = Counter(s for _, s, at in confirmed if at >= NOW - timedelta(days=7))
regs_by_user = defaultdict(set)
for a, s, _ in confirmed:
    regs_by_user[a].add(s)
tags = defaultdict(list)                         # session id -> [(interest id, name, group)]
for sid, iid, name, grp in q("""select st.session_id, i.id, i.name, i.group_name from session_tags st
                                join interests i on i.id=st.interest_id"""):
    tags[sid].append((iid, name, grp))
interests_of = defaultdict(list)                 # user -> [(id, group)]
for uid, iid, grp in q("""select a.user_id, i.id, i.group_name from attendee_interests a
                          join interests i on i.id=a.interest_id"""):
    interests_of[uid].append((iid, grp))
skills_of = {uid: (sk or []) for uid, sk in q("select user_id, skills from networking_profiles")}
active = lambda s: s.status in ("scheduled", "moved")                             # noqa: E731
live = lambda s: active(s) and s.ends_at > NOW and s.event_id in listed_events     # noqa: E731
bookable = {sid for sid, s in sessions.items() if live(s)}
has_seat = lambda sid: regs_by_session[sid] < sessions[sid].capacity             # noqa: E731


def seats(cap: int, reg: int, stype: str) -> tuple:
    left = max(cap - reg, 0)
    unit = "team slots" if stype == "Competition" else "seats"
    if left == 0:
        return left, "Full", "Fully booked"
    if reg / cap >= 0.75:
        return left, "Few seats left", f"Only {left} of {cap} {unit} left"
    return left, "Open", f"{left} of {cap} {unit} left"


def event_stats(event_id: int) -> dict:
    ids = [sid for sid, s in sessions.items() if s.event_id == event_id and s.status != "cancelled"]
    regs = [(a, s) for a, s, _ in confirmed if s in ids]
    return {"sessions": len(ids), "capacity": sum(sessions[i].capacity for i in ids),
            "registrations": len(regs), "attendees": len({a for a, _ in regs})}


# ---------------------------------------------------------------- 1. session cards
for card in get("/api/admin/sessions", ADMIN):
    s = sessions[card["session_id"]]
    reg = regs_by_session[s.id]
    left, label, txt = seats(s.capacity, reg, s.session_type)
    expect("session seats", s.title, (card["registered"], card["capacity"], card["seats_left"], card["seat_label"],
                                      card["seats_text"]), (reg, s.capacity, left, label, txt))
    expect("session seats", f"{s.title} is_live", card["is_live"], live(s))

# ---------------------------------------------------------------- 2. attendee catalog
public = get("/api/events", ADMIN)
truth_listed = sorted((e for e in listed_events if events[e].ends_at > NOW),
                      key=lambda e: (events[e].starts_at, e))
expect("event catalog", "listed event ids", [e["id"] for e in public], truth_listed)
for e in public:
    st = event_stats(e["id"])
    open_ids = sorted(sid for sid in bookable if sessions[sid].event_id == e["id"])
    expect("event catalog", e["title"],
           (e["session_count"], e["total_sessions"], e["registrations"], e["attendees"], e["capacity"]),
           (len(open_ids), st["sessions"], st["registrations"], st["attendees"], st["capacity"]))
    detail = get(f"/api/events/{e['id']}/sessions", ADMIN)
    expect("event catalog", f"{e['title']} open sessions", sorted(x["session_id"] for x in detail), open_ids)
for eid in set(events) - listed_events:          # unapproved / hidden events must 404 (past listed ones may open)
    checked["event catalog"] += 1
    if client.get(f"/api/events/{eid}").status_code != 404:
        problems["event catalog"].append(f"event {eid} ({events[eid].status}) is reachable but not listed")

# ---------------------------------------------------------------- 3. organizer + admin event counts
for oid in {e.organizer_id for e in events.values()} & org_ok:
    for e in get("/api/organizer/events", oid):
        st = event_stats(e["id"])
        expect("organizer counts", e["title"], (e["session_count"], e["registration_count"], e["attendee_count"],
                                                e["capacity"]),
               (st["sessions"], st["registrations"], st["attendees"], st["capacity"]))
for e in get("/api/admin/events", ADMIN):
    st = event_stats(e["id"])
    expect("admin event counts", e["title"], (e["session_count"], e["registrations"], e["attendees"], e["capacity"]),
           (st["sessions"], st["registrations"], st["attendees"], st["capacity"]))
    att = get(f"/api/admin/events/{e['id']}/attendees", ADMIN)
    expect("admin attendee lists", f"{e['title']} totals", (att["total_attendees"], att["total_registrations"]),
           (st["attendees"], st["registrations"]))
    truth_people = {a for a, s, _ in confirmed if sessions[s].event_id == e["id"] and sessions[s].status != "cancelled"}
    expect("admin attendee lists", f"{e['title']} people", {a["user_id"] for a in att["attendees"]}, truth_people)
for sid in list(sessions)[:400]:
    att = get(f"/api/admin/sessions/{sid}/attendees", ADMIN)
    expect("admin attendee lists", f"session {sid}", (att["total"], {a["user_id"] for a in att["attendees"]}),
           (regs_by_session[sid], {a for a, s, _ in confirmed if s == sid}))

ov = get("/api/admin/overview", ADMIN)
expect("admin overview", "users_by_role", ov["users_by_role"], dict(Counter(u.role for u in users.values())))
expect("admin overview", "events_by_status", ov["events_by_status"], dict(Counter(e.status for e in events.values())))
expect("admin overview", "pending events", ov["pending_events"], sum(e.status == "pending_review"
                                                                     for e in events.values()))
expect("admin overview", "pending organizers", ov["pending_organizers"],
       q("select count(*) from organizer_profiles where status='pending'")[0][0])
expect("admin overview", "sessions", ov["total_sessions"], sum(s.status != "cancelled" for s in sessions.values()))

# ---------------------------------------------------------------- 4. admin users list (every page)
offset, seen = 0, 0
while True:
    page = get(f"/api/admin/users?limit=200&offset={offset}", ADMIN)
    expect("admin users", "total", page["total"], len(users))
    for u in page["users"]:
        mine = [s for s in regs_by_user[u["id"]] if sessions[s].status != "cancelled"]
        expect("admin users", f"user {u['id']}", (u["registrations"], u["events_registered"]),
               (len(mine), len({sessions[s].event_id for s in mine})))
    seen += len(page["users"])
    offset += 200
    if offset >= page["total"]:
        break
expect("admin users", "rows across pages", seen, len(users))

# ---------------------------------------------------------------- 5. Feature 1 scores (independent implementation)
points_of = defaultdict(lambda: defaultdict(int))
saved_of = defaultdict(dict)
kinds = defaultdict(dict)
for uid, sid, kind in q("select distinct user_id, session_id, kind from interactions"):
    if kind == "save" or sid not in kinds[uid]:
        kinds[uid][sid] = kind
for uid, sids in regs_by_user.items():               # a registration is as strong a signal as a save
    for sid in sids:
        if kinds[uid].get(sid) != "save":
            kinds[uid][sid] = "registered"
for uid, per in kinds.items():
    for sid, kind in per.items():
        for iid, _, _ in tags[sid]:
            points_of[uid][iid] += 3 if kind in ("save", "registered") else 1
        if kind == "save":
            saved_of[uid][sid] = {iid for iid, _, _ in tags[sid]}


def cos(a: Counter, b: Counter) -> float:
    dot = sum(v * b.get(k, 0) for k, v in a.items())
    n = math.sqrt(sum(v * v for v in a.values())) * math.sqrt(sum(v * v for v in b.values()))
    return dot / n if n else 0.0


def score(uid: int, sid: int, include_unmatched: bool = False):
    s, mine = sessions[sid], interests_of[uid]
    if not mine:                                  # no interests -> no personal match score at all
        return (0, {"interest_match": 0, "category": 0, "views_saves": 0}) if include_unmatched else None
    my_ids = {i for i, _ in mine}
    tag_ids = {i for i, _, _ in tags[sid]}
    matched = my_ids & tag_ids
    blob = " ".join([s.title, s.description, *(n for _, n, _ in tags[sid])]).lower()
    used = [k for k in skills_of.get(uid, []) if re.search(rf"(?<!\w){re.escape(k.lower())}(?!\w)", blob)]
    if not matched and not used and not include_unmatched:
        return None
    # integer arithmetic only: shares as fractions, percentages rounded half up
    pct = lambda num, den: (200 * num + den) // (2 * den) if den else 0      # noqa: E731
    interest = min(100, pct(len(matched), len(my_ids)) + 15 * len(used)) if not used else \
        min(100, pct(20 * len(matched) + 3 * len(used) * len(my_ids), 20 * len(my_ids)))
    areas = {g for _, g in mine}
    if tags[sid]:
        category = pct(sum(1 for _, _, g in tags[sid] if g in areas), len(tags[sid]))
    else:
        category = (100 if s.category in areas else 0) if s.category else 0
    pts = [min(points_of[uid].get(t, 0), 6) for t in tag_ids]
    activity = pct(sum(pts), 6 * len(pts)) if pts else 0
    total = (5 * interest + 3 * category + 2 * activity + 5) // 10           # 0.5/0.3/0.2, half up
    return total, {"interest_match": interest, "category": category, "views_saves": activity}


attendees = [uid for uid, u in users.items() if u.role == "attendee" and u.is_active]
for uid in attendees:
    rec = get(f"/api/attendees/{uid}/recommendations?limit=100", uid)
    if not interests_of[uid]:
        expect("recommendations", f"attendee {uid} no-interest state", rec["has_interests"], False)
        continue
    cards = [c for c in [rec["best_match"], *rec["recommendations"]] if c]
    truth = {sid: sc for sid in bookable - regs_by_user[uid] if has_seat(sid) and (sc := score(uid, sid))}
    expect("recommendations", f"attendee {uid} sessions", sorted(c["session_id"] for c in cards), sorted(truth))
    expect("recommendations", f"attendee {uid} total", rec["total_matches"], len(truth))
    expect("recommendations", f"attendee {uid} by type", rec["counts_by_type"],
           dict(Counter(sessions[s].session_type for s in truth)))
    for c in cards:
        if c["session_id"] in truth:
            expect("match scores", f"attendee {uid} session {c['session_id']}",
                   (c["match_score"], c["score_breakdown"]), truth[c["session_id"]])
            b, ex = c["score_breakdown"], c["score_explained"]
            expect("match explanations", f"attendee {uid} session {c['session_id']} formula", ex["formula"],
                   f"0.5 × {b['interest_match']} + 0.3 × {b['category']} + 0.2 × {b['views_saves']} = "
                   f"{c['match_score']}")
            expect("match explanations", f"attendee {uid} session {c['session_id']} interests text",
                   ex["interest_match"].split(" +")[0],
                   f"{len(c['matched_interests'])} of your {len(interests_of[uid])} interests")
    if cards:
        expect("recommendations", f"attendee {uid} best match is the top score",
               rec["best_match"]["match_score"], max(t[0] for t in truth.values()))
    regs = get(f"/api/attendees/{uid}/registrations", uid)
    expect("my registrations", f"attendee {uid}", sorted(r["session_id"] for r in regs), sorted(regs_by_user[uid]))

# popular (as an attendee with no interests sees it)
no_interest = next((u for u in attendees if not interests_of[u]), None)
if no_interest:
    rec = get(f"/api/attendees/{no_interest}/recommendations", no_interest)
    pop = sorted((s for s in bookable if regs_by_session[s] > 0),
                 key=lambda s: (-regs_by_session[s], -recent_by_session[s], sessions[s].starts_at, s))[:3]
    expect("popular", "top 3 sessions", [p["session_id"] for p in rec["popular"]], pop)
    expect("popular", "their counts", [p["registered"] for p in rec["popular"]], [regs_by_session[s] for s in pop])
    feat = [s for s in sorted(bookable, key=lambda s: (sessions[s].starts_at, s)) if sessions[s].is_featured][:3]
    expect("popular", "featured", [p["session_id"] for p in rec["featured"]], feat)

# ---------------------------------------------------------------- 6. My Schedule
items_of = defaultdict(list)
for uid, sid, in_tt, pref in q("select attendee_id, session_id, in_timetable, preference_score from schedule_items"):
    items_of[uid].append((sid, in_tt, pref))
for uid in attendees:
    view = get(f"/api/attendees/{uid}/schedule", uid)
    items = items_of[uid]
    # attendable: still takes place, and you hold a seat or one is free
    act = [sid for sid, _, _ in items if live(sessions[sid]) and (sid in regs_by_user[uid] or has_seat(sid))]
    clash = {a for a in act for b in act if a != b and sessions[a].starts_at < sessions[b].ends_at
             and sessions[b].starts_at < sessions[a].ends_at}
    # My Schedule scores every saved session, also ones sharing no interest (category + activity still count).
    prefs = {sid: score(uid, sid, include_unmatched=True)[0] if live(sessions[sid]) else round(p)
             for sid, _, p in items}
    expect("my schedule", f"attendee {uid} summary",
           (view["summary"]["saved"], view["summary"]["registered"], view["summary"]["conflicts"],
            view["summary"]["in_timetable"], view["summary"]["timetable_score"]),
           (len(items), sum(sid in regs_by_user[uid] for sid, _, _ in items), len(clash),
            sum(bool(t) for _, t, _ in items), sum(prefs[sid] for sid, t, _ in items if t)))
    for it in view["items"]:
        expect("my schedule", f"attendee {uid} session {it['session_id']} score", it["preference_score"],
               prefs[it["session_id"]])
    missing = regs_by_user[uid] - {sid for sid, _, _ in items}
    checked["integrity"] += 1
    if missing:
        problems["integrity"].append(f"attendee {uid} registered for {sorted(missing)} but they are not in My Schedule")

# ---------------------------------------------------------------- 7. notifications
for uid, unread in q("""select u.id, count(n.id) filter (where n.read_at is null) from users u
                        left join notifications n on n.user_id=u.id group by u.id"""):
    if users[uid].is_active:
        expect("notifications", f"user {uid} unread", get("/api/notifications", uid)["unread"], unread)

# ---------------------------------------------------------------- 8. networking (vector part recomputed)
opted = [uid for uid, in q("""select p.user_id from networking_profiles p join users u on u.id=p.user_id
                              where p.opted_in and u.is_active and u.role='attendee'""")]
prof = {r.user_id: r for r in q("select * from networking_profiles")}
sess_of = defaultdict(set)
for uid in opted:
    sess_of[uid] = {sid for sid in {s for s, _, _ in items_of[uid]} | regs_by_user[uid]
                    if sessions[sid].status != "cancelled"}           # a cancelled session is not shared


def feats(uid: int) -> Counter:
    f = Counter({f"i{i}": 1.0 for i, _ in interests_of[uid]})
    f.update({f"s{' '.join(k.split()).lower()}": 1.0 for k in (prof[uid].skills or [])})
    f.update({f"g{g}": 0.6 for g in (prof[uid].goals or [])})
    return f


for uid in opted:
    res = get(f"/api/attendees/{uid}/networking/matches?limit=50", uid)
    expect("networking", f"attendee {uid} pool", res["opted_in_attendees"], len(opted) - 1)
    for m in res["matches"]:
        other = m["user_id"]
        sim = cos(feats(uid), feats(other))
        shared = sess_of[uid] & sess_of[other]
        expect("networking", f"{uid}->{other} profile similarity", m["similarity"], round(100 * sim))
        expect("networking", f"{uid}->{other} shared sessions", sorted(x["session_id"] for x in m["shared_sessions"]),
               sorted(shared))
        comp = 1.0 if m["complementary_goals"] else 0.0
        total = 0.6 * sim + 0.15 * m["text_similarity"] / 100 + 0.15 * comp + 0.1 * min(len(shared), 2) / 2
        checked["networking"] += 1
        if abs(m["match_score"] - 100 * total) > 1.0:        # text similarity is rounded in the API
            problems["networking"].append(f"{uid}->{other} match {m['match_score']} vs {100 * total:.1f}")

# connections tabs (incoming / outgoing / connected) and their live scores
conns = q("select id, requester_id, addressee_id, status from connections")
for uid in opted:
    lists = get(f"/api/attendees/{uid}/connections", uid)
    truth = {"incoming": sorted(c.id for c in conns if c.addressee_id == uid and c.status == "pending"),
             "outgoing": sorted(c.id for c in conns if c.requester_id == uid and c.status == "pending"),
             "connected": sorted(c.id for c in conns if uid in (c.requester_id, c.addressee_id)
                                 and c.status == "accepted")}
    expect("networking", f"attendee {uid} connection tabs",
           {k: sorted(x["connection_id"] for x in v) for k, v in lists.items()}, truth)
    live_scores = {m["user_id"]: m["match_score"] for m in get(
        f"/api/attendees/{uid}/networking/matches?limit=50", uid)["matches"]}
    for x in [*lists["incoming"], *lists["outgoing"], *lists["connected"]]:
        if x["user_id"] in opted:
            expect("networking", f"{uid}->{x['user_id']} connection score is live", x["match_score"],
                   live_scores.get(x["user_id"], 0))

# ---------------------------------------------------------------- Feature 4 dashboard
from decimal import ROUND_HALF_UP, Decimal  # noqa: E402

accepted = defaultdict(int)
linked = defaultdict(set)
for c in conns:
    linked[c.requester_id].add(c.addressee_id)
    linked[c.addressee_id].add(c.requester_id)
    if c.status == "accepted":
        accepted[c.requester_id] += 1
        accepted[c.addressee_id] += 1
unread_of = dict(q("""select u.id, count(n.id) filter (where n.read_at is null) from users u
                      left join notifications n on n.user_id=u.id group by u.id"""))
note_refs = {r.id: r for r in q("select id, user_id, read_at, event_id, session_id from notifications")}
for uid in attendees:
    d = get(f"/api/attendees/{uid}/dashboard", uid)
    comps = {c["key"]: c for c in d["components"]}
    live_regs = sorted((s for s in regs_by_user[uid] if live(sessions[s])),
                       key=lambda s: (sessions[s].starts_at, s))
    expect("dashboard", f"attendee {uid} summary",
           (d["summary"]["upcoming_sessions"], d["summary"]["events"], d["summary"]["saved_sessions"],
            d["summary"]["connections"], d["summary"]["unread_notifications"], d["summary"]["interests"]),
           (len(live_regs), len({sessions[s].event_id for s in live_regs}), len(items_of[uid]), accepted[uid],
            unread_of.get(uid, 0), len(interests_of[uid])))
    pr = [c["priority"] for c in d["components"]]
    expect("dashboard", f"attendee {uid} ordered by priority", pr, sorted(pr, reverse=True))
    for c in d["components"]:
        f = c["factors"]
        exact = (Decimal("0.5") * Decimal(str(f["urgency"])) + Decimal("0.35") * Decimal(str(f["relevance"]))
                 + Decimal("0.15") * Decimal(str(f["state"]))) * 100
        expect("dashboard", f"attendee {uid} {c['key']} priority", c["priority"],
               float(exact.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)))
    up = comps.get("up_next")
    expect("dashboard", f"attendee {uid} up next", ([x["session_id"] for x in up["items"]], up["total"]) if up
           else None, (live_regs[:5], len(live_regs)) if live_regs else None)
    rec = comps.get("recommended")
    if interests_of[uid] and d["preferences"]["recommendations"]:
        truth = sorted(((sc[0], sid) for sid in bookable - regs_by_user[uid] if has_seat(sid)
                        and (sc := score(uid, sid))),
                       key=lambda t: (-t[0], sessions[t[1]].starts_at, t[1]))[:4]
        expect("dashboard", f"attendee {uid} recommended",
               [(x["match_score"], x["session_id"]) for x in rec["items"]] if rec else [], truth)
    ev = comps.get("my_events")
    expect("dashboard", f"attendee {uid} events", sorted(x["event_id"] for x in ev["items"]) if ev else [],
           sorted({sessions[s].event_id for s in live_regs}))
    for n in (comps.get("notices") or {}).get("items", []):
        checked["dashboard"] += 1
        if n.get("session_id") and sessions.get(n["session_id"]) and sessions[n["session_id"]].ends_at <= NOW:
            problems["dashboard"].append(f"attendee {uid}: notice about finished session {n['session_id']}")
        if n.get("event_id") and events[n["event_id"]].ends_at <= NOW:
            problems["dashboard"].append(f"attendee {uid}: notice about finished event {n['event_id']}")
        nid = n.get("notification_id")
        if nid and (note_refs[nid].user_id != uid or note_refs[nid].read_at is not None):
            problems["dashboard"].append(f"attendee {uid}: notice {nid} is read or not theirs")
    net = comps.get("networking")
    if net and net["opted_in"]:
        expect("dashboard", f"attendee {uid} networking skips existing contacts",
               [m["user_id"] for m in net["items"] if m["user_id"] in linked[uid]], [])

# ---------------------------------------------------------------- 9. integrity invariants
for sid, n in regs_by_session.items():
    checked["integrity"] += 1
    if n > sessions[sid].capacity:
        problems["integrity"].append(f"session {sid} has {n} registrations for {sessions[sid].capacity} seats")
for row in q("""select attendee_id, session_id, count(*) from session_registrations
                group by 1, 2 having count(*) > 1"""):
    problems["integrity"].append(f"duplicate registration rows {tuple(row)}")
for a, s, _ in confirmed:
    checked["integrity"] += 1
    if users[a].role != "attendee":
        problems["integrity"].append(f"user {a} ({users[a].role}) holds a registration for session {s}")
hidden = [(a, s) for a, s, _ in confirmed if sessions[s].event_id not in listed_events
          and events[sessions[s].event_id].status == "published"]
for a, s in hidden:
    problems["integrity"].append(f"registration {a}->{s} on a published but unapproved event")
overlap = 0
for sids in regs_by_user.values():
    live_ids = [s for s in sids if sessions[s].status != "cancelled"]
    overlap += sum(1 for i, a in enumerate(live_ids) for b in live_ids[i + 1:]
                   if sessions[a].starts_at < sessions[b].ends_at and sessions[b].starts_at < sessions[a].ends_at)

# ---------------------------------------------------------------- report
print(f"Audited {len(users)} users, {len(events)} events, {len(sessions)} sessions, "
      f"{len(confirmed)} confirmed registrations.\n")
for name in sorted(set(checked) | set(problems)):
    bad = problems.get(name, [])
    print(f"{'OK  ' if not bad else 'FAIL'} {name:<22} {checked[name]:>6} checks, {len(bad)} mismatches")
    for line in bad[:8]:
        print(f"       - {line}")
    if len(bad) > 8:
        print(f"       ... {len(bad) - 8} more")
print(f"\nInfo: {overlap} pairs of overlapping confirmed registrations. New ones are refused; older ones "
      "(made before that rule, or caused by an organizer moving a session) are flagged in My Schedule.")
sys.exit(1 if any(problems.values()) else 0)
