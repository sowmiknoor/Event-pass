"""Event lifecycle: organizer prepares a draft (rooms, sessions, staff) -> submits -> admin
approves/rejects -> attendees see it only when approved. Admin can also cancel or revoke an
approved event and see who registered. Organizers can check free slots and booked dates."""
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from app.models.enums import Role
from tests.conftest import auth, make_user


def _start():
    return (datetime.now(UTC) + timedelta(days=20)).replace(minute=0, second=0, microsecond=0)


def _draft(client, org, title="Approval Fest", venue="Hall Campus"):
    start = _start()
    r = client.post("/api/organizer/events", headers=auth(org), json={
        "title": title, "venue_name": venue,
        "starts_at": start.isoformat(), "ends_at": (start + timedelta(hours=8)).isoformat()})
    assert r.status_code == 201, r.text
    return r.json(), start


def _prepare(client, org, event, start, *, staff=True):
    """Add a room, a session in that room (no interest tags) and a gate staff member."""
    room = client.post(f"/api/organizer/events/{event['id']}/rooms", headers=auth(org),
                       json={"name": "Hall 1", "capacity": 30}).json()
    s = client.post(f"/api/organizer/events/{event['id']}/sessions", headers=auth(org), json={
        "title": "Untagged talk", "session_type": "Talk", "room_id": room["id"],
        "starts_at": (start + timedelta(hours=1)).isoformat(), "ends_at": (start + timedelta(hours=2)).isoformat()})
    assert s.status_code == 201, s.text
    if staff:
        uid = datetime.now().microsecond
        client.post(f"/api/organizer/events/{event['id']}/staff", headers=auth(org), json={
            "name": "Gate", "email": f"gate{event['id']}-{uid}@test.dev", "password": "password123"})
    return room, s.json()


def _submitted(client, org, title="Approval Fest"):
    event, start = _draft(client, org, title)
    _prepare(client, org, event, start)
    r = client.post(f"/api/organizer/events/{event['id']}/submit", headers=auth(org))
    assert r.status_code == 200, r.text
    return r.json()


def _public_ids(client):
    return [e["id"] for e in client.get("/api/events").json()]


def _notes(client, user):
    return client.get("/api/notifications", headers=auth(user)).json()["items"]


# ---------- organizer: prepare everything before asking the admin ----------
def test_new_event_is_a_draft_and_cannot_be_submitted_until_ready(client, db):
    org = make_user(db, Role.ORGANIZER)
    event, start = _draft(client, org)
    assert event["status"] == "draft" and event["readiness"]["ready"] is False
    r = client.post(f"/api/organizer/events/{event['id']}/submit", headers=auth(org))
    assert r.status_code == 422
    for need in ("room", "session", "gate staff"):
        assert need in r.json()["detail"]

    # a session without a room also blocks submission
    url = f"/api/organizer/events/{event['id']}"
    client.post(f"{url}/rooms", headers=auth(org), json={"name": "Hall 1", "capacity": 30})
    client.post(f"/api/organizer/events/{event['id']}/sessions", headers=auth(org), json={
        "title": "No room yet", "session_type": "Talk", "capacity": 10,
        "starts_at": (start + timedelta(hours=1)).isoformat(), "ends_at": (start + timedelta(hours=2)).isoformat()})
    detail = client.get(f"/api/organizer/events/{event['id']}", headers=auth(org)).json()
    assert detail["readiness"]["sessions_without_room"] == ["No room yet"]
    assert "Choose a room for: No room yet" in client.post(
        f"/api/organizer/events/{event['id']}/submit", headers=auth(org)).json()["detail"]
    assert event["id"] not in _public_ids(client)


def test_room_availability_shows_booked_and_free_slots(client, db):
    org = make_user(db, Role.ORGANIZER)
    event, start = _draft(client, org)
    room, s = _prepare(client, org, event, start)
    # the session's own date in the event's time zone (it can be the day after the event start)
    day = datetime.fromisoformat(s["starts_at"]).astimezone(ZoneInfo(event["timezone"])).date().isoformat()
    a = client.get(f"/api/organizer/events/{event['id']}/availability?date={day}", headers=auth(org)).json()
    hall = next(r for r in a["rooms"] if r["name"] == "Hall 1")
    assert [b["title"] for b in hall["booked"]] == ["Untagged talk"]
    booked = hall["booked"][0]
    assert all(f["ends_at"] <= booked["starts_at"] or f["starts_at"] >= booked["ends_at"] for f in hall["free"])
    assert client.get(f"/api/organizer/events/{event['id']}/availability?date=1999-01-01",
                      headers=auth(org)).status_code == 422


def test_calendar_shows_booked_events_of_everyone_and_own_drafts(client, db):
    org, other, admin = make_user(db, Role.ORGANIZER), make_user(db, Role.ORGANIZER), make_user(db, Role.ADMIN)
    mine, _ = _draft(client, org, "My Draft")
    theirs = _submitted(client, other, "Their Booked Fest")
    hidden, _ = _draft(client, other, "Their Private Draft")
    cal = client.get("/api/organizer/calendar", headers=auth(org)).json()
    by_id = {e["id"]: e for e in cal}
    assert by_id[mine["id"]]["is_mine"] and by_id[theirs["id"]]["status"] == "pending_review"
    assert hidden["id"] not in by_id                                       # other people's drafts stay private
    assert by_id[theirs["id"]]["venue"] == "Hall Campus"
    client.post(f"/api/admin/events/{theirs['id']}/approve", json={}, headers=auth(admin))
    assert {e["id"]: e for e in client.get("/api/organizer/calendar", headers=auth(org)).json()}[
        theirs["id"]]["status"] == "published"


# ---------- admin approval ----------
def test_submission_notifies_admins_and_waits(client, db):
    org, admin = make_user(db, Role.ORGANIZER), make_user(db, Role.ADMIN)
    event = _submitted(client, org)
    assert event["status"] == "pending_review" and event["id"] not in _public_ids(client)
    assert any(n["kind"] == "event.submitted" and "Approval Fest" in n["title"] for n in _notes(client, admin))
    item = next(e for e in client.get("/api/admin/events?status=pending_review", headers=auth(admin)).json()
                if e["id"] == event["id"])
    assert item["session_count"] == 1 and item["phase"] == "pending_review"


def test_approved_event_is_visible_with_untagged_sessions(client, db):
    org, admin = make_user(db, Role.ORGANIZER), make_user(db, Role.ADMIN)
    event = _submitted(client, org)
    client.post(f"/api/admin/events/{event['id']}/approve", json={"note": "Looks good"}, headers=auth(admin))
    assert event["id"] in _public_ids(client)
    sessions = client.get(f"/api/events/{event['id']}/sessions").json()
    assert [s["title"] for s in sessions] == ["Untagged talk"]
    n = _notes(client, org)[0]
    assert n["kind"] == "event.approved" and "Looks good" in n["body"]


def test_rejected_event_hidden_reason_sent_and_resubmittable(client, db):
    org, admin = make_user(db, Role.ORGANIZER), make_user(db, Role.ADMIN)
    event = _submitted(client, org)
    assert client.post(f"/api/admin/events/{event['id']}/reject", json={}, headers=auth(admin)).status_code == 422
    reason = {"reason": "Missing venue details"}
    client.post(f"/api/admin/events/{event['id']}/reject", json=reason, headers=auth(admin))
    assert event["id"] not in _public_ids(client)
    n = _notes(client, org)[0]
    assert n["kind"] == "event.rejected" and "Missing venue details" in n["body"]
    again = client.post(f"/api/organizer/events/{event['id']}/submit", headers=auth(org)).json()
    assert again["status"] == "pending_review" and again["moderation_note"] is None


def test_organizer_cannot_publish_or_approve_themselves(client, db):
    org = make_user(db, Role.ORGANIZER)
    event = _submitted(client, org)
    assert client.post(f"/api/organizer/events/{event['id']}/publish", headers=auth(org)).status_code in (404, 405)
    assert client.post(f"/api/admin/events/{event['id']}/approve", json={}, headers=auth(org)).status_code == 403


# ---------- admin: overview, cancel, revoke, attendees ----------
def test_admin_sees_all_events_with_phase_and_counts(client, db, published_event):
    admin = make_user(db, Role.ADMIN)
    a = make_user(db, Role.ATTENDEE)
    client.post(f"/api/sessions/{published_event['sessions'][0].id}/registrations", headers=auth(a))
    events = client.get("/api/admin/events", headers=auth(admin)).json()
    item = next(e for e in events if e["id"] == published_event["event"].id)
    assert item["phase"] == "upcoming" and item["registrations"] >= 1 and item["attendees"] >= 1
    upcoming = client.get("/api/admin/events?phase=upcoming", headers=auth(admin)).json()
    assert published_event["event"].id in [e["id"] for e in upcoming]


def test_admin_cancels_an_approved_event(client, db, published_event):
    admin = make_user(db, Role.ADMIN)
    pe = published_event
    a = make_user(db, Role.ATTENDEE)
    client.post(f"/api/sessions/{pe['sessions'][0].id}/registrations", headers=auth(a))
    assert client.post(f"/api/admin/events/{pe['event'].id}/cancel", json={}, headers=auth(admin)).status_code == 422
    r = client.post(f"/api/admin/events/{pe['event'].id}/cancel", json={"reason": "Venue flooded"}, headers=auth(admin))
    assert r.json()["status"] == "cancelled"
    assert pe["event"].id not in _public_ids(client)
    assert _notes(client, a)[0]["kind"] == "event.cancelled" and "Venue flooded" in _notes(client, a)[0]["body"]
    org_note = _notes(client, pe["organizer"])[0]
    assert org_note["kind"] == "event.cancelled" and "Venue flooded" in org_note["body"]
    # organizer can still view it but not change it
    assert client.get(f"/api/organizer/events/{pe['event'].id}", headers=auth(pe["organizer"])).status_code == 200
    blocked = client.patch(f"/api/organizer/events/{pe['event'].id}", json={"title": "New name"},
                           headers=auth(pe["organizer"]))
    assert blocked.status_code == 403
    item = client.get(f"/api/attendees/{a.id}/schedule", headers=auth(a)).json()["items"][0]
    assert item["available"] is False


def test_admin_revokes_an_approval(client, db):
    org, admin = make_user(db, Role.ORGANIZER), make_user(db, Role.ADMIN)
    event = _submitted(client, org)
    client.post(f"/api/admin/events/{event['id']}/approve", json={}, headers=auth(admin))
    r = client.post(f"/api/admin/events/{event['id']}/revoke", json={"reason": "Speaker withdrew"}, headers=auth(admin))
    assert r.json()["status"] == "rejected" and event["id"] not in _public_ids(client)
    n = _notes(client, org)[0]
    assert n["kind"] == "event.revoked" and "Speaker withdrew" in n["body"]
    again = client.post(f"/api/organizer/events/{event['id']}/submit", headers=auth(org)).json()
    assert again["status"] == "pending_review"


def test_admin_sees_registered_attendees_with_details(client, db, published_event):
    admin = make_user(db, Role.ADMIN)
    pe = published_event
    a = make_user(db, Role.ATTENDEE)
    for s in pe["sessions"][:2]:
        client.post(f"/api/sessions/{s.id}/registrations", headers=auth(a))
    data = client.get(f"/api/admin/events/{pe['event'].id}/attendees", headers=auth(admin)).json()
    me = next(x for x in data["attendees"] if x["user_id"] == a.id)
    assert me["email"] == a.email and "phone" in me and me["email_verified"] is True
    assert sorted(s["title"] for s in me["sessions"]) == sorted(s.title for s in pe["sessions"][:2])
    attendee = make_user(db, Role.ATTENDEE)
    assert client.get(f"/api/admin/events/{pe['event'].id}/attendees", headers=auth(attendee)).status_code == 403


def test_admin_sees_every_session_and_its_attendees(client, db, published_event):
    admin = make_user(db, Role.ADMIN)
    pe = published_event
    a = make_user(db, Role.ATTENDEE)
    s0 = pe["sessions"][0]
    client.post(f"/api/sessions/{s0.id}/registrations", headers=auth(a))
    rows = client.get(f"/api/admin/sessions?event_id={pe['event'].id}", headers=auth(admin)).json()
    assert sorted(r["title"] for r in rows) == sorted(s.title for s in pe["sessions"])
    row = next(r for r in rows if r["session_id"] == s0.id)
    assert row["event_title"] == "Test Fest" and row["registered"] == 1
    people = client.get(f"/api/admin/sessions/{s0.id}/attendees", headers=auth(admin)).json()
    assert people["total"] == 1 and people["attendees"][0]["email"] == a.email
    overview = client.get("/api/admin/overview", headers=auth(admin)).json()
    assert overview["total_sessions"] >= 3 and overview["total_events"] >= 1
    # the admin can cancel any organizer's session (same rules + notifications as the organizer)
    r = client.post(f"/api/organizer/sessions/{s0.id}/cancel", headers=auth(admin))
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert client.get("/api/notifications", headers=auth(a)).json()["items"][0]["kind"] == "session.cancelled"


# ---------- attendees only see admin-approved events from approved organizers ----------
def test_published_row_without_admin_approval_is_hidden(client, db, published_event):
    """A row marked published by a script (no admin approval record) never reaches attendees."""
    pe = published_event
    pe["event"].approved_at = pe["event"].approved_by_id = None
    db.commit()
    s = pe["sessions"][0]
    attendee = make_user(db, Role.ATTENDEE)
    assert pe["event"].id not in [e["id"] for e in client.get("/api/events").json()]
    assert client.get(f"/api/events/{pe['event'].id}").status_code == 404
    assert client.get(f"/api/sessions/{s.id}").status_code == 404
    assert client.post(f"/api/sessions/{s.id}/registrations", headers=auth(attendee)).status_code == 404


def test_admin_approval_lists_the_event_and_revoking_hides_it(client, db):
    org, admin = make_user(db, Role.ORGANIZER), make_user(db, Role.ADMIN)
    event = _submitted(client, org, "Approved Fest")
    listed = lambda: event["id"] in [e["id"] for e in client.get("/api/events").json()]  # noqa: E731
    assert not listed()
    client.post(f"/api/admin/events/{event['id']}/approve", json={}, headers=auth(admin))
    assert listed()
    client.post(f"/api/admin/events/{event['id']}/revoke", json={"reason": "Wrong venue"}, headers=auth(admin))
    assert not listed()


def test_events_of_a_deactivated_organizer_are_hidden(client, db, published_event):
    pe = published_event
    pe["organizer"].is_active = False
    db.commit()
    assert pe["event"].id not in [e["id"] for e in client.get("/api/events").json()]
