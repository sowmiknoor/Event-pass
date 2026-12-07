"""Regression tests for logic bugs found in the full-software review (2026-12-07)."""
from datetime import UTC, datetime, timedelta

from app.models.enums import Role
from tests.conftest import auth, make_user


def test_dates_without_time_zone_are_rejected_not_a_server_error(client, db, published_event):
    org, event, s = published_event["organizer"], published_event["event"], published_event["sessions"][0]
    naive = (datetime.now() + timedelta(days=11)).replace(microsecond=0).isoformat()   # no +06:00
    r = client.patch(f"/api/organizer/events/{event.id}", json={"starts_at": naive}, headers=auth(org))
    assert r.status_code == 422
    r = client.patch(f"/api/organizer/sessions/{s.id}", json={"starts_at": naive}, headers=auth(org))
    assert r.status_code == 422
    r = client.post(f"/api/organizer/events/{event.id}/sessions", headers=auth(org), json={
        "title": "Naive", "session_type": "Talk", "capacity": 5, "starts_at": naive, "ends_at": naive})
    assert r.status_code == 422


def test_event_start_cannot_be_moved_into_the_past(client, db, published_event):
    org, event = published_event["organizer"], published_event["event"]
    past = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    r = client.patch(f"/api/organizer/events/{event.id}", json={"starts_at": past}, headers=auth(org))
    assert r.status_code == 422


def test_cannot_register_for_or_cancel_a_session_that_has_ended(client, db, published_event):
    s = published_event["sessions"][0]
    attendee = make_user(db, Role.ATTENDEE)
    assert client.post(f"/api/sessions/{s.id}/registrations", headers=auth(attendee)).status_code == 201
    event = published_event["event"]
    event.starts_at = s.starts_at = datetime.now(UTC) - timedelta(hours=3)   # the session is now over
    s.ends_at = datetime.now(UTC) - timedelta(hours=2)
    db.commit()
    late = make_user(db, Role.ATTENDEE)
    r = client.post(f"/api/sessions/{s.id}/registrations", headers=auth(late))
    assert r.status_code == 409 and "ended" in r.text
    r = client.delete(f"/api/sessions/{s.id}/registrations", headers=auth(attendee))
    assert r.status_code == 409


def test_restore_only_applies_to_removed_listings(client, db, published_event):
    admin, event = make_user(db, Role.ADMIN), published_event["event"]
    r = client.post(f"/api/admin/events/{event.id}/restore", headers=auth(admin))
    assert r.status_code == 409                               # a live event must not drop back to draft
    assert client.post(f"/api/admin/events/{event.id}/remove", json={"reason": "Spam listing"},
                       headers=auth(admin)).status_code == 200
    assert client.post(f"/api/admin/events/{event.id}/remove", json={"reason": "Again"},
                       headers=auth(admin)).status_code == 409
    assert client.post(f"/api/admin/events/{event.id}/restore", headers=auth(admin)).json()["status"] == "draft"


def test_events_disappear_when_the_organizer_is_no_longer_an_organizer(client, db, published_event):
    admin, org, event = make_user(db, Role.ADMIN), published_event["organizer"], published_event["event"]
    assert event.id in [e["id"] for e in client.get("/api/events").json()]
    client.patch(f"/api/admin/users/{org.id}", json={"role": "attendee"}, headers=auth(admin))
    assert event.id not in [e["id"] for e in client.get("/api/events").json()]


def test_registration_counts_agree_for_attendee_organizer_and_admin(client, db, published_event):
    pe = published_event
    a, b = make_user(db, Role.ATTENDEE), make_user(db, Role.ATTENDEE)
    for who, s in [(a, pe["sessions"][0]), (a, pe["sessions"][1]), (b, pe["sessions"][0])]:
        assert client.post(f"/api/sessions/{s.id}/registrations", headers=auth(who)).status_code == 201
    public = client.get(f"/api/events/{pe['event'].id}").json()
    assert (public["registrations"], public["attendees"], public["capacity"]) == (3, 2, 6)
    assert public["organizer"]["name"] == "Org"
    mine = client.get(f"/api/organizer/events/{pe['event'].id}", headers=auth(pe["organizer"])).json()
    assert (mine["registration_count"], mine["attendee_count"]) == (3, 2)
    admin = make_user(db, Role.ADMIN)
    row = next(e for e in client.get("/api/admin/events", headers=auth(admin)).json() if e["id"] == pe["event"].id)
    assert (row["registrations"], row["attendees"]) == (3, 2)
    users = client.get(f"/api/admin/users?q={a.email}", headers=auth(admin)).json()["users"]
    assert (users[0]["registrations"], users[0]["events_registered"]) == (2, 1)

    # a cancelled session's registrations stop counting everywhere
    client.post(f"/api/organizer/sessions/{pe['sessions'][0].id}/cancel", headers=auth(pe["organizer"]))
    assert client.get(f"/api/events/{pe['event'].id}").json()["registrations"] == 1


# ---------- real-life rules ----------
def _clashing_session(db, pe, title="Clash"):
    """A second session at exactly the time of pe's first session (another room)."""
    from app.models import Room, Session
    first = pe["sessions"][0]
    room = Room(event_id=pe["event"].id, name=f"Room {title}", capacity=5)
    s = Session(event=pe["event"], room=room, title=title, session_type="Talk", category="Technology",
                starts_at=first.starts_at, ends_at=first.ends_at, capacity=5, tags=[pe["tags"]["AI"]])
    db.add(s)
    db.commit()
    return s


def test_cannot_register_for_two_sessions_at_the_same_time(client, db, published_event):
    pe = published_event
    clash = _clashing_session(db, pe)
    a = make_user(db, Role.ATTENDEE)
    assert client.post(f"/api/sessions/{pe['sessions'][0].id}/registrations", headers=auth(a)).status_code == 201
    r = client.post(f"/api/sessions/{clash.id}/registrations", headers=auth(a))
    assert r.status_code == 409 and pe["sessions"][0].title in r.json()["detail"]
    assert client.post(f"/api/sessions/{pe['sessions'][1].id}/registrations", headers=auth(a)).status_code == 201
    # after cancelling the first one, the clashing session is free to book
    client.delete(f"/api/sessions/{pe['sessions'][0].id}/registrations", headers=auth(a))
    assert client.post(f"/api/sessions/{clash.id}/registrations", headers=auth(a)).status_code == 201


def test_discover_flags_sessions_that_clash_with_your_registrations(client, db, published_event):
    pe = published_event
    clash = _clashing_session(db, pe, "Parallel AI talk")
    a = make_user(db, Role.ATTENDEE)
    t = pe["tags"]
    client.put(f"/api/attendees/{a.id}/interests", json={"interest_ids": [t["AI"].id, t["ML"].id, t["Robotics"].id]},
               headers=auth(a))
    client.post(f"/api/sessions/{pe['sessions'][0].id}/registrations", headers=auth(a))
    r = client.get(f"/api/attendees/{a.id}/recommendations?event_id={pe['event'].id}", headers=auth(a)).json()
    cards = {c["session_id"]: c for c in [r["best_match"], *r["recommendations"]]}
    assert cards[clash.id]["clashes_with"] == [{"session_id": pe["sessions"][0].id, "title": "AI and ML"}]
    assert cards[pe["sessions"][1].id]["clashes_with"] == []


def test_registering_again_after_cancelling_is_dated_now(client, db, published_event):
    from app.models import SessionRegistration
    s, a = published_event["sessions"][1], make_user(db, Role.ATTENDEE)
    client.post(f"/api/sessions/{s.id}/registrations", headers=auth(a))
    reg = db.query(SessionRegistration).filter_by(attendee_id=a.id, session_id=s.id).one()
    reg.created_at = datetime.now(UTC) - timedelta(days=30)          # signed up a month ago ...
    db.commit()
    client.delete(f"/api/sessions/{s.id}/registrations", headers=auth(a))
    client.post(f"/api/sessions/{s.id}/registrations", headers=auth(a))  # ... and again today
    db.expire_all()
    reg = db.query(SessionRegistration).filter_by(attendee_id=a.id, session_id=s.id).one()
    assert datetime.now(UTC) - reg.created_at < timedelta(minutes=1)
    rec = client.get(f"/api/sessions/discover?section=popular&limit=50&event_id={published_event['event'].id}").json()
    assert next(c for c in rec["sessions"] if c["session_id"] == s.id)["recent_registrations"] == 1


def test_networking_ignores_cancelled_sessions_and_scores_connections_live(client, db, published_event):
    from app.models import AttendeeInterest
    pe = published_event
    t, s = pe["tags"], pe["sessions"][1]

    def opted(skills):
        u = make_user(db, Role.ATTENDEE)
        db.add(AttendeeInterest(user_id=u.id, interest_id=t["Robotics"].id))
        db.commit()
        client.put(f"/api/attendees/{u.id}/networking/profile", json={"opted_in": True, "skills": skills},
                   headers=auth(u))
        client.post(f"/api/sessions/{s.id}/registrations", headers=auth(u))
        return u

    a, b = opted(["Rust"]), opted(["Go"])
    shared = lambda: next(m for m in client.get(f"/api/attendees/{a.id}/networking/matches",  # noqa: E731
                                                headers=auth(a)).json()["matches"] if m["user_id"] == b.id)
    assert [x["session_id"] for x in shared()["shared_sessions"]] == [s.id]
    client.post(f"/api/attendees/{a.id}/connections", json={"addressee_id": b.id}, headers=auth(a))
    before = client.get(f"/api/attendees/{a.id}/connections", headers=auth(a)).json()["outgoing"][0]["match_score"]
    client.post(f"/api/organizer/sessions/{s.id}/cancel", headers=auth(pe["organizer"]))
    assert shared()["shared_sessions"] == []
    after = client.get(f"/api/attendees/{a.id}/connections", headers=auth(a)).json()["outgoing"][0]["match_score"]
    assert after == shared()["match_score"] < before                     # live, not the old snapshot


def test_schedule_optimizer_matches_brute_force_on_random_schedules():
    """Weighted interval scheduling must find the true best timetable: compare it with trying
    every subset on 300 random schedules (with locked sessions and walking gaps)."""
    import itertools
    import random

    from app.services.scheduler import LOCK_BONUS, Slot, overlaps, weighted_interval_schedule
    rng = random.Random(471)
    base = datetime(2026, 12, 20, 9, tzinfo=UTC)
    for _ in range(300):
        slots = []
        for k in range(rng.randint(1, 9)):
            start = base + timedelta(minutes=15 * rng.randint(0, 32))
            slots.append(Slot(key=k, start=start, end=start + timedelta(minutes=15 * rng.randint(2, 8)),
                              weight=float(rng.randint(1, 100)), locked=rng.random() < 0.15))
        gap = timedelta(minutes=rng.choice([0, 0, 10, 15]))
        value = lambda chosen: sum(s.weight + (LOCK_BONUS if s.locked else 0) for s in chosen)  # noqa: E731
        best = max(value(c) for n in range(len(slots) + 1) for c in itertools.combinations(slots, n)
                   if all(not overlaps(a, b, gap) for a, b in itertools.combinations(c, 2)))
        got = weighted_interval_schedule(slots, gap)
        assert all(not overlaps(a, b, gap) for a, b in itertools.combinations(got, 2))
        assert value(got) == best
