"""System users and responsibilities: permissions, organizer approval, gate staff, admin."""
from datetime import UTC, datetime, timedelta

from app.core.events import DomainEvent, subscribe, unsubscribe
from app.models.enums import Role
from tests.conftest import auth, make_user


def _event_body():
    start = datetime.now(UTC) + timedelta(days=30)
    return {"title": "New Fest", "starts_at": start.isoformat(), "ends_at": (start + timedelta(days=1)).isoformat()}


def test_pending_organizer_cannot_create_events_until_approved(client, db):
    org = make_user(db, Role.ORGANIZER, approved=False)
    admin = make_user(db, Role.ADMIN)

    r = client.post("/api/organizer/events", json=_event_body(), headers=auth(org))
    assert r.status_code == 403 and "approval" in r.json()["detail"]

    pending = client.get("/api/admin/organizers?status=pending", headers=auth(admin)).json()
    assert org.id in [p["user_id"] for p in pending]
    assert client.post(f"/api/admin/organizers/{org.id}/approve", json={}, headers=auth(admin)).status_code == 200

    r = client.post("/api/organizer/events", json=_event_body(), headers=auth(org))
    assert r.status_code == 201 and r.json()["status"] == "draft"   # rooms, sessions, staff first; then submit

    actions = [a["action"] for a in client.get("/api/admin/audit-logs", headers=auth(admin)).json()]
    assert "organizer.approve" in actions and "event.create" in actions


def test_attendee_cannot_use_organizer_or_admin_routes(client, db):
    attendee = make_user(db, Role.ATTENDEE)
    assert client.post("/api/organizer/events", json=_event_body(), headers=auth(attendee)).status_code == 403
    assert client.get("/api/admin/users", headers=auth(attendee)).status_code == 403


def test_organizer_only_sees_own_events(client, db, published_event):
    other = make_user(db, Role.ORGANIZER)
    event_id = published_event["event"].id
    assert client.get(f"/api/organizer/events/{event_id}", headers=auth(other)).status_code == 404
    owner = published_event["organizer"]
    assert client.get(f"/api/organizer/events/{event_id}", headers=auth(owner)).status_code == 200


def test_organizer_creates_gate_staff_linked_to_event(client, db, published_event):
    owner, event = published_event["organizer"], published_event["event"]
    r = client.post(f"/api/organizer/events/{event.id}/staff", headers=auth(owner), json={
        "name": "Gate One", "email": "gate1@test.dev", "password": "password123", "duty": "North gate"})
    assert r.status_code == 201
    staff_id = r.json()["user_id"]

    login = client.post("/api/auth/login", json={"email": "gate1@test.dev", "password": "password123"}).json()
    assert login["user"]["role"] == "gate_staff" and "checkin:record" in login["user"]["permissions"]
    assignments = client.get("/api/staff/assignments", headers=auth_id(staff_id)).json()
    assert [a["event_id"] for a in assignments] == [event.id]


def auth_id(user_id: int) -> dict:
    return {"X-User-Id": str(user_id)}


def test_admin_can_revoke_and_restore_a_permission(client, db):
    admin = make_user(db, Role.ADMIN)
    attendee = make_user(db, Role.ATTENDEE)
    perms = client.get("/api/admin/permissions", headers=auth(admin)).json()["roles"]["attendee"]

    reduced = [p for p in perms if p != "recommendations:view"]
    assert client.put("/api/admin/permissions/attendee", json={"permissions": reduced},
                      headers=auth(admin)).status_code == 200
    assert client.get(f"/api/attendees/{attendee.id}/recommendations",
                      headers=auth(attendee)).status_code == 403

    client.put("/api/admin/permissions/attendee", json={"permissions": perms}, headers=auth(admin))
    assert client.get(f"/api/attendees/{attendee.id}/recommendations",
                      headers=auth(attendee)).status_code == 200
    assert client.put("/api/admin/permissions/admin", json={"permissions": []},
                      headers=auth(admin)).status_code == 400


def test_admin_removes_listing_and_it_leaves_the_catalog(client, db, published_event):
    admin = make_user(db, Role.ADMIN)
    event_id = published_event["event"].id
    assert event_id in [e["id"] for e in client.get("/api/events").json()]
    r = client.post(f"/api/admin/events/{event_id}/remove", json={"reason": "Fraudulent listing"},
                    headers=auth(admin))
    assert r.json()["status"] == "removed"
    assert event_id not in [e["id"] for e in client.get("/api/events").json()]
    client.post(f"/api/admin/events/{event_id}/restore", headers=auth(admin))


def test_deactivated_user_cannot_log_in(client, db):
    admin = make_user(db, Role.ADMIN)
    user = make_user(db, Role.ATTENDEE)
    client.patch(f"/api/admin/users/{user.id}", json={"is_active": False}, headers=auth(admin))
    r = client.post("/api/auth/login", json={"email": user.email, "password": "pw123456"})
    assert r.status_code == 403


def test_email_verification_flow(client):
    reg = client.post("/api/auth/register", json={
        "name": "Verify Me", "email": "verify@test.dev", "phone": "01712345678", "password": "password123"}).json()
    assert reg["user"]["email_verified"] is False
    token = reg["dev_verification_url"].split("token=")[1]
    # the verification token must not work as a login token
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    assert client.post("/api/auth/verify-email", json={"token": token}).json()["email_verified"] is True


def test_session_cancel_emits_domain_event(client, published_event):
    received = []
    handler = subscribe(DomainEvent.SESSION_CANCELLED)(lambda **p: received.append(p))
    try:
        s = published_event["sessions"][2]
        client.post(f"/api/organizer/sessions/{s.id}/cancel", headers=auth(published_event["organizer"]))
        assert received and received[0]["session_id"] == s.id
    finally:
        unsubscribe(DomainEvent.SESSION_CANCELLED, handler)   # keep the app's own subscribers
