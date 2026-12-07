"""Feature 3 - AI-Powered Attendee Networking Matcher (and its links to Features 1 and 2)."""
import uuid

import pytest

from app.models import AttendeeInterest, Interest
from app.models.enums import Role
from tests.conftest import auth, make_user


@pytest.fixture()
def topics(db):
    uid = uuid.uuid4().hex[:6]
    t = {n: Interest(name=f"{n} {uid}", group_name="Technology") for n in ("AI", "ML", "Robotics", "Design")}
    db.add_all(t.values())
    db.commit()
    return t


def person(client, db, topics, interests=(), skills=(), goals=(), opted_in=True, **extra):
    user = make_user(db, Role.ATTENDEE)
    for n in interests:
        db.add(AttendeeInterest(user_id=user.id, interest_id=topics[n].id))
    db.commit()
    body = {"opted_in": opted_in, "skills": list(skills), "goals": list(goals), **extra}
    r = client.put(f"/api/attendees/{user.id}/networking/profile", json=body, headers=auth(user))
    assert r.status_code == 200, r.text
    return user


def matches(client, user):
    return client.get(f"/api/attendees/{user.id}/networking/matches", headers=auth(user))


def test_must_opt_in_and_have_something_to_match_on(client, db, topics):
    user = make_user(db, Role.ATTENDEE)
    assert matches(client, user).status_code == 403
    r = client.put(f"/api/attendees/{user.id}/networking/profile", json={"opted_in": True}, headers=auth(user))
    assert r.status_code == 422                                   # no interests and no skills


def test_profile_includes_feature1_interests(client, db, topics):
    me = person(client, db, topics, interests=["AI"], skills=["Python"], headline="CS student")
    p = client.get(f"/api/attendees/{me.id}/networking/profile", headers=auth(me)).json()
    assert p["interests"] == [topics["AI"].name] and p["skills"] == ["Python"] and p["opted_in"]


def test_ranking_uses_cosine_similarity_and_explains(client, db, topics):
    me = person(client, db, topics, interests=["AI", "ML"], skills=["Python"])
    alice = person(client, db, topics, interests=["AI", "ML"], skills=["python "])     # same, different case
    carol = person(client, db, topics, interests=["AI"])
    bob = person(client, db, topics, interests=["Design"], skills=["Figma"])          # nothing in common
    hidden = person(client, db, topics, interests=["AI", "ML"], skills=["Python"], opted_in=False)

    ranked = matches(client, me).json()["matches"]
    ids = [m["user_id"] for m in ranked]
    assert ids.index(alice.id) < ids.index(carol.id)
    assert bob.id not in ids and hidden.id not in ids               # no overlap / not opted in
    top = ranked[ids.index(alice.id)]
    assert top["similarity"] == 100 and top["shared_skills"] == ["python"]
    assert sorted(top["shared_interests"]) == sorted([topics["AI"].name, topics["ML"].name])
    assert "email" not in top                                       # no contact details in matches


def test_complementary_goals_create_a_match(client, db, topics):
    me = person(client, db, topics, interests=["AI"], goals=["Find a mentor"])
    mentor = person(client, db, topics, interests=["Design"], goals=["Mentor others"])
    m = next(x for x in matches(client, me).json()["matches"] if x["user_id"] == mentor.id)
    assert m["complementary_goals"] and m["match_score"] == 15


def test_shared_sessions_from_feature2_boost_the_match(client, db, topics, published_event):
    me = person(client, db, topics, interests=["AI"])
    other = person(client, db, topics, interests=["Robotics"], skills=["ROS"])
    s = published_event["sessions"][0]
    for u in (me, other):
        client.post(f"/api/attendees/{u.id}/schedule", json={"session_id": s.id}, headers=auth(u))
    m = next(x for x in matches(client, me).json()["matches"] if x["user_id"] == other.id)
    assert m["shared_sessions"] == [{"session_id": s.id, "title": s.title}] and m["match_score"] > 0


def test_connection_request_lifecycle_and_privacy(client, db, topics):
    me = person(client, db, topics, interests=["AI"], linkedin_url="https://linkedin.com/in/me")
    alice = person(client, db, topics, interests=["AI"], linkedin_url="https://linkedin.com/in/alice")
    url = f"/api/attendees/{me.id}/connections"

    r = client.post(url, json={"addressee_id": alice.id, "message": "Hi!"}, headers=auth(me))
    assert r.status_code == 201 and r.json()["match_score"] > 0
    assert client.post(url, json={"addressee_id": alice.id}, headers=auth(me)).status_code == 409
    back = client.post(f"/api/attendees/{alice.id}/connections", json={"addressee_id": me.id}, headers=auth(alice))
    assert back.status_code == 409 and "accept it" in back.json()["detail"]

    mine = client.get(url, headers=auth(me)).json()
    assert len(mine["outgoing"]) == 1 and "email" not in mine["outgoing"][0]
    conn_id = mine["outgoing"][0]["connection_id"]
    assert client.post(f"{url}/{conn_id}/accept", headers=auth(me)).status_code == 404     # only the addressee

    incoming = client.get(f"/api/attendees/{alice.id}/connections", headers=auth(alice)).json()["incoming"]
    assert incoming[0]["message"] == "Hi!"
    accepted = client.post(f"/api/attendees/{alice.id}/connections/{conn_id}/accept", headers=auth(alice))
    assert accepted.json()["status"] == "accepted"

    (friend,) = client.get(url, headers=auth(me)).json()["connected"]
    assert friend["email"] == alice.email and friend["linkedin_url"] == "https://linkedin.com/in/alice"
    status = next(m for m in matches(client, me).json()["matches"] if m["user_id"] == alice.id)["connection"]
    assert status["status"] == "accepted"


def test_decline_then_request_again_and_withdraw(client, db, topics):
    me = person(client, db, topics, interests=["ML"])
    bob = person(client, db, topics, interests=["ML"])
    url = f"/api/attendees/{me.id}/connections"
    cid = client.post(url, json={"addressee_id": bob.id}, headers=auth(me)).json()["connection_id"]
    client.post(f"/api/attendees/{bob.id}/connections/{cid}/decline", headers=auth(bob))
    again = client.post(url, json={"addressee_id": bob.id}, headers=auth(me))
    assert again.status_code == 201
    assert client.delete(f"{url}/{again.json()['connection_id']}", headers=auth(me)).status_code == 204
    assert client.get(url, headers=auth(me)).json()["outgoing"] == []


def test_cannot_connect_with_people_who_are_not_opted_in(client, db, topics):
    me = person(client, db, topics, interests=["AI"])
    shy = person(client, db, topics, interests=["AI"], opted_in=False)
    r = client.post(f"/api/attendees/{me.id}/connections", json={"addressee_id": shy.id}, headers=auth(me))
    assert r.status_code == 404


def test_invalid_profile_values_are_rejected(client, db, topics):
    user = person(client, db, topics, interests=["AI"])
    url = f"/api/attendees/{user.id}/networking/profile"
    assert client.put(url, json={"opted_in": True, "goals": ["Become famous"]}, headers=auth(user)).status_code == 422
    bad_link = {"opted_in": True, "linkedin_url": "http://x.com"}
    assert client.put(url, json=bad_link, headers=auth(user)).status_code == 422
