"""Feature 4 - Dynamic Event Experience Personalization (attendee dashboard).

Real-life scenarios: sessions are placed at exact times relative to now (starting in an
hour, already over, overlapping ...) and the dashboard must react the way an attendee
needs it to, using only data the other features produce.
"""
import uuid
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

import pytest

from app.models import (
    AttendeeInterest,
    Booking,
    EntrySlot,
    EntrySlotAssignment,
    EntrySlotConfig,
    Event,
    Interest,
    Room,
    Session,
    Ticket,
    TicketCategory,
)
from app.models.enums import Role
from app.services.personalization import Component, decay, order, preferences, until_text, wants
from tests.conftest import admin_approval, auth, make_user

NOW = lambda: datetime.now(UTC)  # noqa: E731


# ---------------------------------------------------------------- fixtures
@pytest.fixture()
def topics(db):
    uid = uuid.uuid4().hex[:6]
    t = {n: Interest(name=f"{n} {uid}", group_name=g) for n, g in
         [("AI", "Technology"), ("ML", "Technology"), ("Robotics", "Technology"),
          ("Startups", "Career & Community"), ("Careers", "Career & Community"), ("Pitching", "Career & Community")]}
    db.add_all(t.values())
    db.commit()
    return t


@pytest.fixture()
def fest(db, topics):
    """A published, admin-approved event that started an hour ago and runs two days, with
    sessions at chosen offsets (hours from now)."""
    org = make_user(db, Role.ORGANIZER)
    now = NOW().replace(microsecond=0)
    event = Event(organizer_id=org.id, title=f"Fest {uuid.uuid4().hex[:4]}", starts_at=now - timedelta(hours=3),
                  ends_at=now + timedelta(days=2), **admin_approval(db))
    db.add(event)
    db.flush()
    room = Room(event_id=event.id, name="Hall", capacity=200)
    db.add(room)
    db.flush()

    rooms = {"Hall": room}

    def session(title, start_h, dur_h=1, tags=("AI",), capacity=50, featured=False, stype="Talk", room_name="Hall"):
        if room_name not in rooms:
            rooms[room_name] = Room(event_id=event.id, name=room_name, capacity=200)
            db.add(rooms[room_name])
            db.flush()
        s = Session(event=event, room=rooms[room_name], title=title, session_type=stype,
                    category=topics[tags[0]].group_name,
                    starts_at=now + timedelta(hours=start_h), ends_at=now + timedelta(hours=start_h + dur_h),
                    capacity=capacity, tags=[topics[t] for t in tags], is_featured=featured)
        db.add(s)
        db.commit()
        return s

    return {"event": event, "organizer": org, "session": session, "now": now}


def attendee(client, db, topics, names=("AI", "ML", "Robotics")):
    a = make_user(db, Role.ATTENDEE)
    if names:
        r = client.put(f"/api/attendees/{a.id}/interests", json={"interest_ids": [topics[n].id for n in names]},
                       headers=auth(a))
        assert r.status_code == 200, r.text
    return a


def dash(client, a):
    r = client.get(f"/api/attendees/{a.id}/dashboard", headers=auth(a))
    assert r.status_code == 200, r.text
    return r.json()


def comp(d, key):
    return next((c for c in d["components"] if c["key"] == key), None)


def keys(d):
    return [c["key"] for c in d["components"]]


def register(client, a, s):
    r = client.post(f"/api/sessions/{s.id}/registrations", headers=auth(a))
    assert r.status_code == 201, r.text


# ---------------------------------------------------------------- the policy itself
def test_policy_math_is_explicit_and_bounded():
    assert decay(0, 12) == 1.0 and decay(-5, 12) == 1.0
    assert decay(12, 12) == pytest.approx(0.5) and decay(24, 12) == pytest.approx(0.25)
    c = Component("x", "X", urgency=0.8, relevance=0.6, state=1.0)
    assert c.priority == 76.0                                         # 100 * (0.40 + 0.21 + 0.15)
    assert Component("x", "X", urgency=0.512, relevance=0.69, state=0.4).priority == 55.8   # 55.75 rounds up
    assert Component("x", "X", urgency=3, relevance=-1, state=0.5).priority == 57.5     # factors clamped to 0..1
    a, b = Component("notices", "N", 0.5, 0.5, 0.5), Component("up_next", "U", 0.5, 0.5, 0.5)
    assert [x.key for x in order([a, b])] == ["up_next", "notices"]                 # stable tie-break
    assert [until_text(m) for m in (0, 0.4, 25, 59.97, 61, 190, 60 * 24 * 3)] == [
        "now", "now", "in 25 min", "in 1 h", "in 1 h 1 min", "in 3 h 10 min", "in 3 days"]


def test_preferences_default_on_and_schedule_changes_cannot_be_muted():
    assert preferences(None) == {"reminders": True, "announcements": True, "networking": True,
                                 "recommendations": True}
    off = {"announcements": False, "networking": False}
    assert not wants(off, "event.announcement") and not wants(off, "connection.requested")
    for kind in ("session.cancelled", "session.updated", "event.cancelled", "event.unavailable"):
        assert wants({k: False for k in preferences(None)}, kind)


# ---------------------------------------------------------------- composition by attendee state
def test_new_attendee_gets_setup_first_and_popular_fallback(client, db, topics, fest):
    s = fest["session"]("Popular talk", 5, tags=("AI",))
    register(client, attendee(client, db, topics), s)          # someone else made it popular
    new = attendee(client, db, topics, names=())
    d = dash(client, new)
    assert keys(d)[0] == "get_started"
    steps = {x["key"]: x["done"] for x in comp(d, "get_started")["steps"]}
    assert steps["interests"] is False and steps["register"] is False
    real_top3 = client.get("/api/sessions/discover?section=popular&limit=3").json()["sessions"]
    assert [x["session_id"] for x in comp(d, "popular")["popular"]] == [x["session_id"] for x in real_top3]
    assert all(x["registered"] > 0 for x in comp(d, "popular")["popular"])     # popular = really registered
    assert not comp(d, "up_next") and not comp(d, "recommended")          # nothing personal yet
    assert d["summary"]["upcoming_sessions"] == 0


def test_soon_registered_session_outranks_general_recommendations(client, db, topics, fest):
    soon = fest["session"]("Robotics lab", 1, tags=("Robotics",))
    fest["session"]("Deep learning talk", 30, tags=("AI", "ML"))
    a = attendee(client, db, topics)
    register(client, a, soon)
    d = dash(client, a)
    up = comp(d, "up_next")
    assert keys(d)[0] == "up_next" and up["priority"] > comp(d, "recommended")["priority"]
    assert up["items"][0]["session_id"] == soon.id and up["items"][0]["reminder"].startswith("Starts in 1 h")
    assert up["factors"]["urgency"] == pytest.approx(decay(1, 12), abs=0.01)


def test_same_session_far_away_is_less_urgent_and_order_changes(client, db, topics, fest):
    far = fest["session"]("Far robotics", 40, tags=("Robotics",))
    a = attendee(client, db, topics)
    register(client, a, far)
    d = dash(client, a)
    up = comp(d, "up_next")
    assert up["factors"]["urgency"] < 0.15 and "reminder" not in up["items"][0]   # outside the 24 h window


def test_reminders_preference_removes_reminders(client, db, topics, fest):
    s = fest["session"]("Morning AI", 2)
    a = attendee(client, db, topics)
    register(client, a, s)
    assert "reminder" in comp(dash(client, a), "up_next")["items"][0]
    client.put(f"/api/attendees/{a.id}/notification-preferences", json={"reminders": False}, headers=auth(a))
    assert "reminder" not in comp(dash(client, a), "up_next")["items"][0]


def test_finished_and_cancelled_sessions_are_never_shown_as_upcoming(client, db, topics, fest):
    running = fest["session"]("Running now", -0.5, dur_h=1)
    later = fest["session"]("Later today", 6)
    a = attendee(client, db, topics)
    register(client, a, running)
    register(client, a, later)
    running.starts_at, running.ends_at = fest["now"] - timedelta(hours=2), fest["now"] - timedelta(hours=1)
    db.commit()                                                 # ... and now it is over
    d = dash(client, a)
    assert [x["session_id"] for x in comp(d, "up_next")["items"]] == [later.id]
    client.post(f"/api/organizer/sessions/{later.id}/cancel", headers=auth(fest["organizer"]))
    d = dash(client, a)
    assert comp(d, "up_next") is None and d["summary"]["upcoming_sessions"] == 0


def test_happening_now_is_maximally_urgent(client, db, topics, fest):
    s = fest["session"]("Live keynote", -0.25, dur_h=1)
    a = attendee(client, db, topics)
    register(client, a, s)
    up = comp(dash(client, a), "up_next")
    assert up["items"][0]["happening_now"] and up["factors"]["urgency"] == 1.0
    assert up["items"][0]["reminder"].startswith("Happening now")


def test_two_students_with_different_interests_get_different_dashboards(client, db, topics, fest):
    tech_talk = fest["session"]("Neural nets", 8, tags=("AI", "ML"))
    biz_talk = fest["session"]("Pitch night", 8, tags=("Startups", "Pitching"))
    soon = fest["session"]("Robot demo", 1, tags=("Robotics",))
    tech = attendee(client, db, topics, ("AI", "ML", "Robotics"))
    biz = attendee(client, db, topics, ("Startups", "Careers", "Pitching"))
    register(client, tech, soon)
    t, b = dash(client, tech), dash(client, biz)
    assert comp(t, "recommended")["items"][0]["session_id"] == tech_talk.id
    assert comp(b, "recommended")["items"][0]["session_id"] == biz_talk.id
    assert keys(t)[0] == "up_next" and keys(b)[0] != "up_next" and keys(t) != keys(b)


# ---------------------------------------------------------------- reuse of Features 1-3, no duplication
def test_recommendations_are_feature1_scores_excluding_registered_and_flag_relations(client, db, topics, fest):
    mine = fest["session"]("ML workshop", 3, tags=("ML",))
    parallel = fest["session"]("ML panel", 3, tags=("ML", "AI"))
    later = fest["session"]("AI ethics", 10, tags=("AI",))
    a = attendee(client, db, topics)
    register(client, a, mine)
    rec = comp(dash(client, a), "recommended")
    discover = client.get(f"/api/attendees/{a.id}/recommendations?limit=100&event_id={fest['event'].id}",
                          headers=auth(a)).json()
    f1 = {c["session_id"]: c["match_score"] for c in [discover["best_match"], *discover["recommendations"]]}
    items = {c["session_id"]: c for c in rec["items"]}
    assert mine.id not in items                                       # already registered
    assert all(items[sid]["match_score"] == f1[sid] for sid in items)  # same numbers as Discover
    assert items[parallel.id]["clashes_with"] == [{"session_id": mine.id, "title": "ML workshop"}]
    assert items[parallel.id]["related_to"] == [{"session_id": mine.id, "title": "ML workshop"}]
    assert items[later.id]["clashes_with"] == []


def test_recommendations_preference_switches_to_popular_fallback(client, db, topics, fest):
    s = fest["session"]("AI talk", 5)
    register(client, attendee(client, db, topics), s)
    a = attendee(client, db, topics)
    assert comp(dash(client, a), "recommended")
    client.put(f"/api/attendees/{a.id}/notification-preferences", json={"recommendations": False}, headers=auth(a))
    d = dash(client, a)
    assert comp(d, "recommended") is None and comp(d, "popular") is not None


def test_action_needed_uses_feature2_conflicts_and_seat_pressure(client, db, topics, fest):
    a1 = fest["session"]("Saved A", 4, tags=("AI",))
    a2 = fest["session"]("Saved B", 4.5, tags=("ML",))               # overlaps Saved A
    tight = fest["session"]("Tight lab", 20, tags=("Robotics",), capacity=4)
    a = attendee(client, db, topics)
    for s in (a1, a2, tight):
        assert client.post(f"/api/attendees/{a.id}/schedule", json={"session_id": s.id},
                           headers=auth(a)).status_code == 201
    for _ in range(3):                                                # 3 of 4 seats go to others
        register(client, attendee(client, db, topics), tight)
    kinds = {x["kind"]: x for x in comp(dash(client, a), "action_needed")["items"]}
    view = client.get(f"/api/attendees/{a.id}/schedule", headers=auth(a)).json()
    assert kinds["saved_conflicts"]["text"].startswith(f"{view['summary']['conflicts']} sessions")
    assert "Only 1 seats left" in kinds["few_seats"]["text"]
    assert "saved_soon" in kinds                                      # Saved A starts within 48 h


def test_clash_after_organizer_moves_a_session_is_top_priority(client, db, topics, fest):
    x = fest["session"]("Session X", 3)
    y = fest["session"]("Session Y", 5, room_name="Hall B")            # another room, so the move is allowed
    a = attendee(client, db, topics)
    register(client, a, x)
    register(client, a, y)
    moved = (fest["now"] + timedelta(hours=3)).isoformat()            # organizer moves Y onto X
    r = client.patch(f"/api/organizer/sessions/{y.id}", headers=auth(fest["organizer"]),
                     json={"starts_at": moved, "ends_at": (fest["now"] + timedelta(hours=4)).isoformat()})
    assert r.status_code == 200, r.text
    act = comp(dash(client, a), "action_needed")
    assert act["items"][0]["kind"] == "registration_clash" and act["items"][0]["severity"] == "high"
    up = comp(dash(client, a), "up_next")
    assert all(item["clashes_with"] for item in up["items"])


def test_cancelled_saved_session_asks_to_be_removed_but_finished_one_does_not(client, db, topics, fest):
    gone = fest["session"]("Will be cancelled", 6)
    over = fest["session"]("Already over", 7)
    a = attendee(client, db, topics)
    for s in (gone, over):
        client.post(f"/api/attendees/{a.id}/schedule", json={"session_id": s.id}, headers=auth(a))
    client.post(f"/api/organizer/sessions/{gone.id}/cancel", headers=auth(fest["organizer"]))
    over.starts_at, over.ends_at = fest["now"] - timedelta(hours=3), fest["now"] - timedelta(hours=2)
    db.commit()
    texts = [x["text"] for x in comp(dash(client, a), "action_needed")["items"] if x["kind"] == "unavailable"]
    assert texts == ["“Will be cancelled” was cancelled - remove it from your schedule"]


# ---------------------------------------------------------------- notices
def test_change_notices_appear_disappear_when_read_or_stale(client, db, topics, fest):
    s = fest["session"]("Moved talk", 5)
    a = attendee(client, db, topics)
    register(client, a, s)
    client.patch(f"/api/organizer/sessions/{s.id}", headers=auth(fest["organizer"]),
                 json={"starts_at": (fest["now"] + timedelta(hours=6)).isoformat(),
                       "ends_at": (fest["now"] + timedelta(hours=7)).isoformat()})
    notices = comp(dash(client, a), "notices")
    assert notices["items"][0]["kind"] == "session.updated" and notices["items"][0]["session_id"] == s.id
    client.post(f"/api/notifications/{notices['items'][0]['notification_id']}/read", headers=auth(a))
    assert comp(dash(client, a), "notices") is None                  # read -> gone
    client.patch(f"/api/organizer/sessions/{s.id}", headers=auth(fest["organizer"]),
                 json={"starts_at": (fest["now"] + timedelta(hours=8)).isoformat(),
                       "ends_at": (fest["now"] + timedelta(hours=9)).isoformat()})
    assert comp(dash(client, a), "notices") is not None
    s.starts_at, s.ends_at = fest["now"] - timedelta(hours=2), fest["now"] - timedelta(hours=1)
    db.commit()
    assert comp(dash(client, a), "notices") is None                  # session over -> no longer relevant


def test_announcements_reach_attendees_respecting_preferences(client, db, topics, fest):
    s = fest["session"]("AI talk", 5)
    keen, muted = attendee(client, db, topics), attendee(client, db, topics)
    client.put(f"/api/attendees/{muted.id}/notification-preferences", json={"announcements": False},
               headers=auth(muted))
    register(client, keen, s)
    register(client, muted, s)
    r = client.post(f"/api/organizer/events/{fest['event'].id}/announcements", headers=auth(fest["organizer"]),
                    json={"title": "Doors open at 9:30", "body": "Bring your student ID."})
    assert r.status_code == 201
    bell = lambda u: [n["title"] for n in client.get("/api/notifications", headers=auth(u)).json()["items"]]  # noqa: E731
    assert any("Doors open" in t for t in bell(keen)) and not any("Doors open" in t for t in bell(muted))
    assert comp(dash(client, keen), "notices")["items"][0]["title"] == "Doors open at 9:30"
    assert comp(dash(client, muted), "notices") is None
    late = attendee(client, db, topics)                              # registers after it was posted
    register(client, late, fest["session"]("Later AI", 9))
    assert comp(dash(client, late), "notices")["items"][0]["title"] == "Doors open at 9:30"
    assert [x["title"] for x in client.get(f"/api/events/{fest['event'].id}/announcements").json()] == [
        "Doors open at 9:30"]


def test_schedule_changes_are_delivered_even_with_everything_switched_off(client, db, topics, fest):
    s = fest["session"]("Critical", 5)
    a = attendee(client, db, topics)
    client.put(f"/api/attendees/{a.id}/notification-preferences",
               json={"reminders": False, "announcements": False, "networking": False, "recommendations": False},
               headers=auth(a))
    register(client, a, s)
    client.post(f"/api/organizer/sessions/{s.id}/cancel", headers=auth(fest["organizer"]))
    kinds = [n["kind"] for n in client.get("/api/notifications", headers=auth(a)).json()["items"]]
    assert "session.cancelled" in kinds
    assert comp(dash(client, a), "notices")["items"][0]["kind"] == "session.cancelled"


def test_announcement_rules(client, db, topics, fest):
    other = make_user(db, Role.ORGANIZER)
    url = f"/api/organizer/events/{fest['event'].id}/announcements"
    body = {"title": "Hello", "body": "World!"}
    assert client.post(url, json=body, headers=auth(other)).status_code == 404       # not your event
    assert client.post(url, json=body, headers=auth(attendee(client, db, topics))).status_code == 403
    assert client.post(url, json={"title": "", "body": ""}, headers=auth(fest["organizer"])).status_code == 422
    fest["event"].ends_at = fest["now"] - timedelta(minutes=1)
    db.commit()
    assert client.post(url, json=body, headers=auth(fest["organizer"])).status_code == 409   # event over
    draft = client.post("/api/organizer/events", headers=auth(fest["organizer"]), json={
        "title": "Draft fest", "starts_at": (fest["now"] + timedelta(days=9)).isoformat(),
        "ends_at": (fest["now"] + timedelta(days=10)).isoformat()}).json()
    assert client.post(f"/api/organizer/events/{draft['id']}/announcements", json=body,
                       headers=auth(fest["organizer"])).status_code == 409             # nobody can see it


# ---------------------------------------------------------------- networking (Feature 3 reuse)
def test_networking_suggests_new_people_only_and_surfaces_requests(client, db, topics, fest):
    def opted(names):
        u = attendee(client, db, topics, names)
        client.put(f"/api/attendees/{u.id}/networking/profile", json={"opted_in": True, "skills": ["Python"]},
                   headers=auth(u))
        return u

    me, friend = opted(("AI", "ML", "Robotics")), opted(("AI", "ML", "Robotics"))
    stranger = opted(("AI", "ML", "Careers"))
    client.post(f"/api/attendees/{friend.id}/connections", json={"addressee_id": me.id}, headers=auth(friend))
    net = comp(dash(client, me), "networking")
    ids = [m["user_id"] for m in net["items"]]
    assert friend.id not in ids and stranger.id in ids                # pending request -> not suggested again
    assert net["pending_incoming"] == 1 and net["factors"]["urgency"] == 0.7
    assert any(x["kind"] == "connection_requests" for x in comp(dash(client, me), "action_needed")["items"])
    live = client.get(f"/api/attendees/{me.id}/networking/matches", headers=auth(me)).json()["matches"]
    assert next(m for m in net["items"] if m["user_id"] == stranger.id)["match_score"] == next(
        m["match_score"] for m in live if m["user_id"] == stranger.id)
    client.put(f"/api/attendees/{me.id}/notification-preferences", json={"networking": False}, headers=auth(me))
    assert comp(dash(client, me), "networking") is None


def test_not_opted_in_attendee_gets_a_low_priority_prompt(client, db, topics, fest):
    a = attendee(client, db, topics)
    net = comp(dash(client, a), "networking")
    assert net["opted_in"] is False and net["priority"] < 25


# ---------------------------------------------------------------- tickets / entry windows: only real data
def test_ticket_and_entry_window_shown_only_when_issued(client, db, topics, fest):
    s = fest["session"]("AI talk", 5)
    a = attendee(client, db, topics)
    register(client, a, s)
    ev = comp(dash(client, a), "my_events")["items"][0]
    assert ev["ticket"] is None and ev["entry_window"] is None       # nothing issued -> nothing invented
    cat = TicketCategory(event_id=fest["event"].id, name="Student", price=0, quantity=10)
    db.add(cat)
    db.flush()
    booking = Booking(attendee_id=a.id, event_id=fest["event"].id, ticket_category_id=cat.id, total_amount=0,
                      status="paid")
    db.add(booking)
    db.flush()
    db.add(Ticket(booking_id=booking.id, attendee_id=a.id, event_id=fest["event"].id, code=uuid.uuid4().hex))
    config = EntrySlotConfig(event_id=fest["event"].id, slot_minutes=10, capacity_per_slot=20,
                             window_start=fest["now"] + timedelta(hours=4), window_end=fest["now"] + timedelta(hours=5))
    db.add(config)
    db.flush()
    slot = EntrySlot(config_id=config.id, event_id=fest["event"].id, starts_at=fest["now"] + timedelta(hours=4),
                     ends_at=fest["now"] + timedelta(hours=4, minutes=10), capacity=20, assigned_count=1)
    db.add(slot)
    db.flush()
    db.add(EntrySlotAssignment(event_id=fest["event"].id, slot_id=slot.id, attendee_id=a.id))
    db.commit()
    ev = comp(dash(client, a), "my_events")["items"][0]
    assert ev["ticket"]["status"] == "valid" and ev["entry_window"] is not None


# ---------------------------------------------------------------- consistency, access, reactivity
def test_dashboard_is_ordered_by_its_own_priorities_and_counts_are_real(client, db, topics, fest):
    sessions = [fest["session"](f"S{i}", 2 + 3 * i, tags=(("AI", "ML", "Robotics")[i % 3],)) for i in range(4)]
    a = attendee(client, db, topics)
    register(client, a, sessions[0])
    register(client, a, sessions[2])
    client.post(f"/api/attendees/{a.id}/schedule", json={"session_id": sessions[3].id}, headers=auth(a))
    d = dash(client, a)
    pr = [c["priority"] for c in d["components"]]
    assert pr == sorted(pr, reverse=True)
    for c in d["components"]:
        f = c["factors"]
        exact = (Decimal("0.5") * Decimal(str(f["urgency"])) + Decimal("0.35") * Decimal(str(f["relevance"]))
                 + Decimal("0.15") * Decimal(str(f["state"]))) * 100
        assert c["priority"] == float(exact.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
        assert c["reasons"]
    assert d["summary"]["upcoming_sessions"] == 2 and d["summary"]["events"] == 1
    assert d["summary"]["saved_sessions"] == 3                         # 2 by registering + 1 saved
    assert d["headline"] == d["components"][0]["reasons"][0]


def test_registering_reorders_the_dashboard(client, db, topics, fest):
    soon = fest["session"]("Imminent AI", 0.5, tags=("AI", "ML"))
    a = attendee(client, db, topics)
    before = dash(client, a)
    assert comp(before, "up_next") is None
    register(client, a, soon)
    after = dash(client, a)
    rec = comp(after, "recommended")
    assert keys(after)[0] == "up_next"
    assert rec is None or soon.id not in [x["session_id"] for x in rec["items"]]   # no longer suggested


def test_only_the_attendee_or_an_admin_can_see_a_dashboard(client, db, topics, fest):
    a, b = attendee(client, db, topics), attendee(client, db, topics)
    assert client.get(f"/api/attendees/{a.id}/dashboard", headers=auth(b)).status_code == 403
    assert client.get(f"/api/attendees/{a.id}/dashboard", headers=auth(fest["organizer"])).status_code == 403
    assert client.get(f"/api/attendees/{a.id}/dashboard", headers=auth(make_user(db, Role.ADMIN))).status_code == 200
    assert client.put(f"/api/attendees/{a.id}/notification-preferences", json={"networking": False},
                      headers=auth(b)).status_code == 403


def test_preferences_round_trip_partial_updates_and_audit(client, db, topics, fest):
    a = attendee(client, db, topics)
    url = f"/api/attendees/{a.id}/notification-preferences"
    assert all(client.get(url, headers=auth(a)).json()["preferences"].values())
    client.put(url, json={"announcements": False}, headers=auth(a))
    p = client.put(url, json={"reminders": False}, headers=auth(a)).json()["preferences"]
    assert p == {"reminders": False, "announcements": False, "networking": True, "recommendations": True}
    assert dash(client, a)["preferences"] == p
    admin = make_user(db, Role.ADMIN)
    logs = client.get("/api/admin/audit-logs?action=preferences", headers=auth(admin)).json()
    assert any(x["actor_id"] == a.id for x in logs)


def test_interest_without_setup_marks_steps_done(client, db, topics, fest):
    s = fest["session"]("AI talk", 5)
    a = attendee(client, db, topics)
    register(client, a, s)
    assert comp(dash(client, a), "get_started") is None              # verified, interests, registered
    db.add(AttendeeInterest(user_id=a.id, interest_id=topics["Careers"].id))
    db.commit()
    assert dash(client, a)["summary"]["interests"] == 4
