"""Real-world rules found in the full audit: organizer validations, F1 skills and
minimum interests, F2 availability, and notifications created by real actions."""
from datetime import UTC, datetime, timedelta

from app.models import AttendeeInterest, Session
from app.models.enums import Role
from tests.conftest import auth, make_user


def _org(pe):
    return auth(pe["organizer"])


def _session_body(start, hours=1, **extra):
    return {"title": "New session", "session_type": "Talk", "starts_at": start.isoformat(),
            "ends_at": (start + timedelta(hours=hours)).isoformat(), "capacity": 2, **extra}


def _room_id(client, pe):
    return client.get(f"/api/organizer/events/{pe['event'].id}/rooms", headers=_org(pe)).json()[0]["id"]


# ---------- organizer: date/time, room, speaker, capacity ----------
def test_room_cannot_be_double_booked(client, published_event):
    pe = published_event
    s0 = pe["sessions"][0]                                   # in room "Hall"
    body = _session_body(s0.starts_at + timedelta(minutes=30), room_id=_room_id(client, pe))
    r = client.post(f"/api/organizer/events/{pe['event'].id}/sessions", json=body, headers=_org(pe))
    assert r.status_code == 409 and "already booked" in r.json()["detail"]


def test_speaker_cannot_be_in_two_places(client, published_event):
    pe = published_event
    url = f"/api/organizer/events/{pe['event'].id}/sessions"
    s0 = pe["sessions"][0]
    first = client.post(url, json=_session_body(s0.starts_at + timedelta(hours=5), speaker_names=["Dr. X"]),
                        headers=_org(pe))
    assert first.status_code == 201
    clash = client.post(url, json=_session_body(s0.starts_at + timedelta(hours=5, minutes=30),
                                                speaker_names=["Dr. X"]), headers=_org(pe))
    assert clash.status_code == 409 and "Dr. X" in clash.json()["detail"]


def test_capacity_cannot_drop_below_registrations(client, db, published_event):
    pe = published_event
    s = pe["sessions"][1]
    for _ in range(2):
        client.post(f"/api/sessions/{s.id}/registrations", headers=auth(make_user(db, Role.ATTENDEE)))
    r = client.patch(f"/api/organizer/sessions/{s.id}", json={"capacity": 1}, headers=_org(pe))
    assert r.status_code == 422 and "2 people" in r.json()["detail"]


def test_event_dates_must_keep_all_sessions_inside(client, published_event):
    pe = published_event
    e = pe["event"]
    r = client.patch(f"/api/organizer/events/{e.id}", headers=_org(pe),
                     json={"ends_at": (e.starts_at + timedelta(hours=4)).isoformat()})   # day-2 session left out
    assert r.status_code == 422 and "outside" in r.json()["detail"]


def test_new_event_cannot_start_in_the_past_or_use_unknown_timezone(client, published_event):
    pe = published_event
    past = datetime.now(UTC) - timedelta(days=1)
    body = {"title": "Old", "starts_at": past.isoformat(), "ends_at": (past + timedelta(hours=2)).isoformat()}
    assert client.post("/api/organizer/events", json=body, headers=_org(pe)).status_code == 422
    future = datetime.now(UTC) + timedelta(days=3)
    body = {"title": "Zone", "starts_at": future.isoformat(), "ends_at": (future + timedelta(hours=2)).isoformat(),
            "timezone": "Mars/Base"}
    assert client.post("/api/organizer/events", json=body, headers=_org(pe)).status_code == 422


def test_cancel_and_reinstate_session(client, published_event):
    pe = published_event
    s = pe["sessions"][2]
    assert client.post(f"/api/organizer/sessions/{s.id}/cancel", headers=_org(pe)).status_code == 200
    assert client.post(f"/api/organizer/sessions/{s.id}/cancel", headers=_org(pe)).status_code == 409
    back = client.post(f"/api/organizer/sessions/{s.id}/reinstate", headers=_org(pe))
    assert back.status_code == 200 and back.json()["status"] == "scheduled"


def test_reinstate_refused_when_room_was_rebooked(client, published_event):
    pe = published_event
    s0 = pe["sessions"][0]
    client.post(f"/api/organizer/sessions/{s0.id}/cancel", headers=_org(pe))
    body = _session_body(s0.starts_at, room_id=_room_id(client, pe))
    created = client.post(f"/api/organizer/events/{pe['event'].id}/sessions", json=body, headers=_org(pe))
    assert created.status_code == 201
    r = client.post(f"/api/organizer/sessions/{s0.id}/reinstate", headers=_org(pe))
    assert r.status_code == 409


def test_moving_a_session_marks_it_moved(client, published_event):
    pe = published_event
    s = pe["sessions"][2]
    new_start = s.starts_at + timedelta(hours=3)
    r = client.patch(f"/api/organizer/sessions/{s.id}", headers=_org(pe), json={
        "starts_at": new_start.isoformat(), "ends_at": (new_start + timedelta(hours=1)).isoformat()})
    assert r.status_code == 200 and r.json()["status"] == "moved"
    same = client.patch(f"/api/organizer/sessions/{pe['sessions'][1].id}", json={"title": "Robots 2"}, headers=_org(pe))
    assert same.json()["status"] == "scheduled"              # a title change is not a move


# ---------- Feature 1: minimum interests, skills ----------
def test_cannot_remove_below_three_interests(client, db, published_event):
    a = make_user(db, Role.ATTENDEE)
    t = published_event["tags"]
    ids = [t["AI"].id, t["ML"].id, t["Robotics"].id]
    client.put(f"/api/attendees/{a.id}/interests", json={"interest_ids": ids}, headers=auth(a))
    r = client.delete(f"/api/attendees/{a.id}/interests/{ids[0]}", headers=auth(a))
    assert r.status_code == 400 and "at least 3" in r.json()["detail"]


def test_skills_are_used_for_recommendations_and_shared_with_networking(client, db, published_event):
    a = make_user(db, Role.ATTENDEE)
    t = published_event["tags"]
    client.put(f"/api/attendees/{a.id}/interests", json={"interest_ids": [t["AI"].id, t["ML"].id, t["Robotics"].id]},
               headers=auth(a))
    r = client.put(f"/api/attendees/{a.id}/skills", json={"skills": ["Public Speaking", "health"]}, headers=auth(a))
    assert r.json()["skills"] == ["Public Speaking", "health"]
    recs = client.get(f"/api/attendees/{a.id}/recommendations?limit=10", headers=auth(a)).json()
    cards = [recs["best_match"], *recs["recommendations"]]
    health = next(c for c in cards if c["title"] == "Health only")       # no shared interest, but uses a skill
    assert health["matched_skills"] == ["health"] and "health skill" in health["why"]
    profile = client.get(f"/api/attendees/{a.id}/networking/profile", headers=auth(a)).json()
    assert profile["skills"] == ["Public Speaking", "health"] and profile["opted_in"] is False


# ---------- Feature 2: availability and live scores ----------
def test_unpublished_event_sessions_become_unavailable_in_schedule(client, db, published_event):
    pe = published_event
    a = make_user(db, Role.ATTENDEE)
    s = pe["sessions"][0]
    client.post(f"/api/attendees/{a.id}/schedule", json={"session_id": s.id}, headers=auth(a))
    client.post(f"/api/organizer/events/{pe['event'].id}/unpublish", headers=_org(pe))
    item = client.get(f"/api/attendees/{a.id}/schedule", headers=auth(a)).json()["items"][0]
    assert item["available"] is False and item["event_status"] == "draft"
    r = client.post(f"/api/attendees/{a.id}/schedule/optimize", json={}, headers=auth(a)).json()
    assert "cancelled or has already ended" in r["dropped"][0]["reason"] or r["dropped"]


def test_schedule_scores_follow_interest_changes(client, db, published_event):
    t, s = published_event["tags"], published_event["sessions"][2]       # "Health only"
    a = make_user(db, Role.ATTENDEE)
    client.put(f"/api/attendees/{a.id}/interests", json={"interest_ids": [t["AI"].id, t["ML"].id, t["Robotics"].id]},
               headers=auth(a))
    client.post(f"/api/attendees/{a.id}/schedule", json={"session_id": s.id}, headers=auth(a))
    before = client.get(f"/api/attendees/{a.id}/schedule", headers=auth(a)).json()["items"][0]["preference_score"]
    client.put(f"/api/attendees/{a.id}/interests", json={"interest_ids": [t["AI"].id, t["ML"].id, t["Health"].id]},
               headers=auth(a))
    after = client.get(f"/api/attendees/{a.id}/schedule", headers=auth(a)).json()["items"][0]["preference_score"]
    assert after > before


# ---------- notifications from real actions ----------
def _notes(client, user):
    return client.get("/api/notifications", headers=auth(user)).json()


def test_cancel_and_move_notify_registered_and_saving_attendees(client, db, published_event):
    pe = published_event
    s = pe["sessions"][2]
    registered, saver, bystander = (make_user(db, Role.ATTENDEE) for _ in range(3))
    client.post(f"/api/sessions/{s.id}/registrations", headers=auth(registered))
    client.post(f"/api/attendees/{saver.id}/schedule", json={"session_id": s.id}, headers=auth(saver))

    new_start = s.starts_at + timedelta(hours=2)
    client.patch(f"/api/organizer/sessions/{s.id}", headers=_org(pe), json={
        "starts_at": new_start.isoformat(), "ends_at": (new_start + timedelta(hours=1)).isoformat()})
    moved = _notes(client, registered)["items"][0]
    assert moved["kind"] == "session.updated" and "has moved" in moved["title"] and "New time" in moved["body"]

    client.post(f"/api/organizer/sessions/{s.id}/cancel", headers=_org(pe))
    for u in (registered, saver):
        n = _notes(client, u)
        assert n["items"][0]["kind"] == "session.cancelled" and n["unread"] >= 1
    assert _notes(client, bystander)["items"] == []


def test_admin_decisions_and_removals_notify(client, db, published_event):
    admin = make_user(db, Role.ADMIN)
    pending = make_user(db, Role.ORGANIZER, approved=False)
    client.post(f"/api/admin/organizers/{pending.id}/approve", json={}, headers=auth(admin))
    assert _notes(client, pending)["items"][0]["kind"] == "organizer.approved"

    pe = published_event
    a = make_user(db, Role.ATTENDEE)
    client.post(f"/api/sessions/{pe['sessions'][0].id}/registrations", headers=auth(a))
    client.post(f"/api/admin/events/{pe['event'].id}/remove", json={"reason": "Duplicate listing"}, headers=auth(admin))
    assert _notes(client, a)["items"][0]["kind"] == "event.unavailable"
    org_note = _notes(client, pe["organizer"])["items"][0]
    assert org_note["kind"] == "event.removed" and "Duplicate listing" in org_note["body"]


def test_connection_notifications_and_read_state(client, db, published_event):
    t = published_event["tags"]
    me, other = make_user(db, Role.ATTENDEE), make_user(db, Role.ATTENDEE)
    for u in (me, other):
        db.add(AttendeeInterest(user_id=u.id, interest_id=t["AI"].id))
    db.commit()
    for u in (me, other):
        client.put(f"/api/attendees/{u.id}/networking/profile", json={"opted_in": True}, headers=auth(u))
    cid = client.post(f"/api/attendees/{me.id}/connections", json={"addressee_id": other.id},
                      headers=auth(me)).json()["connection_id"]
    note = _notes(client, other)
    assert note["items"][0]["kind"] == "connection.requested" and note["unread"] == 1
    client.post(f"/api/attendees/{other.id}/connections/{cid}/accept", headers=auth(other))
    assert _notes(client, me)["items"][0]["kind"] == "connection.accepted"

    nid = note["items"][0]["id"]
    assert client.post(f"/api/notifications/{nid}/read", headers=auth(me)).status_code == 404     # not mine
    assert client.post(f"/api/notifications/{nid}/read", headers=auth(other)).json()["read"] is True
    client.post("/api/notifications/read-all", headers=auth(me))
    assert _notes(client, me)["unread"] == 0


def test_session_rows_in_db_are_unchanged_by_failed_validation(client, db, published_event):
    pe = published_event
    s0 = pe["sessions"][0]
    bad = client.patch(f"/api/organizer/sessions/{s0.id}", headers=_org(pe),
                       json={"starts_at": (s0.ends_at + timedelta(hours=1)).isoformat()})   # ends before start
    assert bad.status_code == 422
    db.expire_all()
    assert db.get(Session, s0.id).starts_at == s0.starts_at


def test_remove_actions_return_a_truly_empty_204(client, db, published_event):
    """Regression: 204 responses used to carry 'content-type: application/json' with no body,
    which made the browser fail with 'Unexpected end of JSON input' on every remove/cancel."""
    a = make_user(db, Role.ATTENDEE)
    s = published_event["sessions"][1]
    client.post(f"/api/sessions/{s.id}/registrations", headers=auth(a))
    r = client.delete(f"/api/sessions/{s.id}/registrations", headers=auth(a))
    assert r.status_code == 204 and r.content == b"" and "json" not in r.headers.get("content-type", "")
    client.post(f"/api/attendees/{a.id}/schedule", json={"session_id": s.id}, headers=auth(a))
    r = client.delete(f"/api/attendees/{a.id}/schedule/{s.id}", headers=auth(a))
    assert r.status_code == 204 and r.content == b""
