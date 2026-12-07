"""Feature 1 - Interest-Based Event Experience Recommender."""
from datetime import timedelta

from app.models.enums import Role
from tests.conftest import auth, make_user


def _set_interests(client, attendee, ids):
    return client.put(f"/api/attendees/{attendee.id}/interests", json={"interest_ids": ids}, headers=auth(attendee))


def test_interest_selection_needs_three_topics(client, db, published_event):
    attendee = make_user(db, Role.ATTENDEE)
    t = published_event["tags"]
    assert _set_interests(client, attendee, [t["AI"].id, t["ML"].id]).status_code == 400
    r = _set_interests(client, attendee, [t["AI"].id, t["ML"].id, t["Robotics"].id])
    assert r.status_code == 200 and r.json()["count"] == 3


def test_attendee_cannot_read_another_attendees_interests(client, db):
    a, b = make_user(db, Role.ATTENDEE), make_user(db, Role.ATTENDEE)
    assert client.get(f"/api/attendees/{a.id}/interests", headers=auth(b)).status_code == 403


def test_recommendations_rank_by_match_and_explain(client, db, published_event):
    attendee = make_user(db, Role.ATTENDEE)
    t = published_event["tags"]
    _set_interests(client, attendee, [t["AI"].id, t["ML"].id, t["Robotics"].id])

    r = client.get(f"/api/attendees/{attendee.id}/recommendations", headers=auth(attendee)).json()
    assert r["has_interests"] is True
    best = r["best_match"]
    assert best["title"] == "AI and ML"                      # 2 of 3 interests beat 1 of 3
    assert best["score_breakdown"]["interest_match"] == 67   # 2 of your 3 interests
    assert best["why_long"].startswith("2 of your 3 interests")
    titles = [best["title"]] + [c["title"] for c in r["recommendations"]]
    assert "Health only" not in titles                       # no shared interest -> not recommended
    assert r["counts_by_type"] == {"Talk": 1, "Workshop": 1}


def test_saves_raise_the_activity_score(client, db, published_event):
    attendee = make_user(db, Role.ATTENDEE)
    t, robots = published_event["tags"], published_event["sessions"][1]
    _set_interests(client, attendee, [t["AI"].id, t["ML"].id, t["Robotics"].id])
    url = f"/api/attendees/{attendee.id}/recommendations?event_id={published_event['event'].id}"
    before = client.get(url, headers=auth(attendee)).json()
    score = {c["title"]: c["match_score"] for c in [before["best_match"], *before["recommendations"]]}

    client.post(f"/api/attendees/{attendee.id}/interactions", json={"session_id": robots.id, "kind": "save"},
                headers=auth(attendee))
    after = client.get(url, headers=auth(attendee)).json()
    new = {c["title"]: c["match_score"] for c in [after["best_match"], *after["recommendations"]]}
    assert new["Robots"] > score["Robots"]


def test_no_interests_falls_back_to_popular_and_featured(client, db, published_event):
    attendee = make_user(db, Role.ATTENDEE)
    url = f"/api/attendees/{attendee.id}/recommendations?event_id={published_event['event'].id}"
    r = client.get(url, headers=auth(attendee)).json()
    assert r["has_interests"] is False
    assert r["popular"] == []                                # nobody registered yet -> nothing is "popular"
    assert "Robots" in [s["title"] for s in r["featured"]]

    robots = published_event["sessions"][1]
    client.post(f"/api/sessions/{robots.id}/registrations", headers=auth(make_user(db, Role.ATTENDEE)))
    popular = client.get(url, headers=auth(attendee)).json()["popular"]
    assert [(p["title"], p["badge"], p["registered"]) for p in popular] == [("Robots", "#1 Popular", 1)]
    assert popular[0]["highlight"] == "1 person has registered"


def test_counts_come_only_from_real_registrations(client, db, published_event):
    s = published_event["sessions"][1]                       # capacity 2, nobody registered
    assert client.get(f"/api/sessions/{s.id}").json()["registered"] == 0
    card = client.post(f"/api/sessions/{s.id}/registrations", headers=auth(make_user(db, Role.ATTENDEE))).json()
    assert (card["registered"], card["capacity"], card["seats_text"]) == (1, 2, "1 of 2 seats left")
    assert client.get(f"/api/sessions/{s.id}").json()["registered"] == 1


def test_registered_sessions_drop_out_and_capacity_is_enforced(client, db, published_event):
    t, ai_session = published_event["tags"], published_event["sessions"][0]
    attendees = [make_user(db, Role.ATTENDEE) for _ in range(3)]
    for a in attendees[:2]:
        assert client.post(f"/api/sessions/{ai_session.id}/registrations", headers=auth(a)).status_code == 201
    assert client.post(f"/api/sessions/{ai_session.id}/registrations",
                       headers=auth(attendees[2])).status_code == 409   # capacity 2

    a = attendees[0]
    _set_interests(client, a, [t["AI"].id, t["ML"].id, t["Robotics"].id])
    r = client.get(f"/api/attendees/{a.id}/recommendations", headers=auth(a)).json()
    assert r["best_match"]["title"] == "Robots"


def test_discover_sections_are_public(client, published_event):
    assert client.get("/api/sessions/discover?section=popular&limit=2").status_code == 200
    assert client.get("/api/sessions/discover?section=nope").status_code == 422


def test_reopening_a_session_does_not_inflate_the_score(client, db, published_event):
    attendee = make_user(db, Role.ATTENDEE)
    t, ai_ml = published_event["tags"], published_event["sessions"][0]
    _set_interests(client, attendee, [t["AI"].id, t["ML"].id, t["Robotics"].id])
    url = f"/api/attendees/{attendee.id}/recommendations?event_id={published_event['event'].id}"
    view = {"session_id": ai_ml.id, "kind": "view"}
    client.post(f"/api/attendees/{attendee.id}/interactions", json=view, headers=auth(attendee))
    once = client.get(url, headers=auth(attendee)).json()["best_match"]["score_breakdown"]["views_saves"]
    for _ in range(10):
        client.post(f"/api/attendees/{attendee.id}/interactions", json=view, headers=auth(attendee))
    again = client.get(url, headers=auth(attendee)).json()["best_match"]["score_breakdown"]["views_saves"]
    assert once == again == 17                               # 1 pt per tag out of 6


def test_focused_session_beats_one_that_only_touches_your_topics(client, db, published_event):
    """Same 2 matching topics: a 2-tag session scores higher than one diluted with unrelated tags."""
    from app.models import Session
    attendee = make_user(db, Role.ATTENDEE)
    t, pe = published_event["tags"], published_event
    focused = pe["sessions"][0]                              # tags: AI, ML
    broad = Session(event=pe["event"], room=focused.room, title="Broad", session_type="Talk",
                    category="Technology", starts_at=focused.starts_at, ends_at=focused.ends_at, capacity=2,
                    tags=[t["AI"], t["ML"], t["Health"]])
    db.add(broad)
    db.commit()
    _set_interests(client, attendee, [t["AI"].id, t["ML"].id, t["Robotics"].id])
    r = client.get(f"/api/attendees/{attendee.id}/recommendations?event_id={pe['event'].id}",
                   headers=auth(attendee)).json()
    score = {c["title"]: c for c in [r["best_match"], *r["recommendations"]]}
    assert score["AI and ML"]["match_score"] > score["Broad"]["match_score"]
    assert score["Broad"]["score_breakdown"]["category"] < 100   # its Health tag is outside your areas


def test_full_sessions_are_not_recommended(client, db, published_event):
    t, robots = published_event["tags"], published_event["sessions"][1]          # capacity 2
    a = make_user(db, Role.ATTENDEE)
    _set_interests(client, a, [t["AI"].id, t["ML"].id, t["Robotics"].id])
    url = f"/api/attendees/{a.id}/recommendations?limit=100&event_id={published_event['event'].id}"
    ids = lambda r: [c["session_id"] for c in [r["best_match"], *r["recommendations"]] if c]  # noqa: E731
    assert robots.id in ids(client.get(url, headers=auth(a)).json())
    for _ in range(2):
        client.post(f"/api/sessions/{robots.id}/registrations", headers=auth(make_user(db, Role.ATTENDEE)))
    assert robots.id not in ids(client.get(url, headers=auth(a)).json())        # closed -> not recommended


def test_registrations_count_as_the_strongest_interest_signal(client, db, published_event):
    t, pe = published_event["tags"], published_event
    a = make_user(db, Role.ATTENDEE)
    _set_interests(client, a, [t["AI"].id, t["ML"].id, t["Robotics"].id])
    url = f"/api/attendees/{a.id}/recommendations?limit=100&event_id={pe['event'].id}"
    def score():
        r = client.get(url, headers=auth(a)).json()
        return {c["title"]: c["score_breakdown"]["views_saves"] for c in [r["best_match"], *r["recommendations"]]}
    assert score()["Robots"] == 0
    from app.models import Room, Session
    extra = Session(event=pe["event"], room=Room(event_id=pe["event"].id, name="Lab R", capacity=5),
                    title="More robots", session_type="Talk", category="Technology",
                    starts_at=pe["sessions"][2].starts_at + timedelta(hours=3),
                    ends_at=pe["sessions"][2].starts_at + timedelta(hours=4), capacity=5, tags=[t["Robotics"]])
    db.add(extra)
    db.commit()
    client.post(f"/api/sessions/{extra.id}/registrations", headers=auth(a))
    assert score()["Robots"] == 50                       # 3 pts on the Robotics tag out of 6



def test_two_of_three_interests_is_67_percent_and_every_number_is_reproducible(client, db, published_event):
    """The user's question: '2 of my 3 interests match - why 87%?'. Every part is now a plain
    share stated in words, and the total is exactly 0.5*I + 0.3*A + 0.2*V (half up)."""
    t, pe = published_event["tags"], published_event
    a = make_user(db, Role.ATTENDEE)
    _set_interests(client, a, [t["AI"].id, t["ML"].id, t["Robotics"].id])        # all "Technology"
    url = f"/api/attendees/{a.id}/recommendations?limit=100&event_id={pe['event'].id}"
    card = lambda: next(c for c in (lambda r: [r["best_match"], *r["recommendations"]])(  # noqa: E731
        client.get(url, headers=auth(a)).json()) if c["title"] == "AI and ML")

    c = card()                                     # session tags: AI, ML (both Technology)
    assert c["score_breakdown"] == {"interest_match": 67, "category": 100, "views_saves": 0}
    assert c["match_score"] == 64                  # 0.5*67 + 0.3*100 + 0.2*0 = 63.5 -> 64
    assert c["score_explained"]["interest_match"] == "2 of your 3 interests"
    assert c["score_explained"]["category"] == "2 of its 2 topics are in your interest areas"
    assert c["score_explained"]["formula"] == "0.5 × 67 + 0.3 × 100 + 0.2 × 0 = 64"

    robots = pe["sessions"][1]                     # tags: Robotics only
    client.post(f"/api/attendees/{a.id}/interactions", json={"session_id": robots.id, "kind": "save"},
                headers=auth(a))
    assert card()["match_score"] == 64             # saving a Robotics session adds nothing to AI/ML
    client.post(f"/api/attendees/{a.id}/interactions", json={"session_id": pe["sessions"][0].id, "kind": "view"},
                headers=auth(a))
    c = card()                                     # 1 pt on AI and on ML: (1/6 + 1/6) / 2 = 17%
    assert c["score_breakdown"]["views_saves"] == 17
    assert c["match_score"] == 67                  # 33.5 + 30 + 3.4 = 66.9 -> 67
    assert c["score_explained"]["views_saves"].startswith("AI ") and "1/6 pts" in c["score_explained"]["views_saves"]
