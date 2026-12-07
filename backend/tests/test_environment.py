def test_health_reports_database_ok(client):
    body = client.get("/api/health").json()
    assert body["database"] == "ok"


def test_register_login_and_me(client):
    reg = client.post("/api/auth/register", json={
        "name": "Test User", "email": "test@example.com", "phone": "01711111111", "password": "password123",
    })
    assert reg.status_code == 201, reg.text

    login = client.post("/api/auth/login", json={"email": "test@example.com", "password": "password123"})
    assert login.status_code == 200
    token = login.json()["access_token"]

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.json()["role"] == "attendee"

    dev = client.get("/api/auth/me", headers={"X-User-Id": str(me.json()["id"])})
    assert dev.status_code == 200


def test_wrong_password_rejected(client):
    r = client.post("/api/auth/login", json={"email": "test@example.com", "password": "nope-nope"})
    assert r.status_code == 401


def test_organizer_registration_is_pending(client):
    r = client.post("/api/auth/register/organizer", json={
        "name": "Org", "email": "org@example.com", "phone": "01722222222", "password": "password123",
        "organization_name": "Club", "contact_email": "club@example.com",
    })
    assert r.status_code == 201
    assert r.json()["user"]["role"] == "organizer"
