"""Feature 2 - Conflict-Free Smart Schedule Builder (and its links to Feature 1)."""
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.models import Event, Interest, Room, Session
from app.models.enums import Role
from app.services.scheduler import Slot, find_conflicts, weighted_interval_schedule
from tests.conftest import admin_approval, auth, make_user

T0 = datetime(2030, 1, 1, 9, 0, tzinfo=UTC)
h = lambda x: T0 + timedelta(hours=x)  # noqa: E731


# ---------- the algorithm ----------
def test_wis_picks_maximum_total_weight():
    a, b, c = Slot(1, h(0), h(2), 5), Slot(2, h(1), h(3), 6), Slot(3, h(2), h(4), 5)
    assert [s.key for s in weighted_interval_schedule([a, b, c])] == [1, 3]       # 5+5 beats 6


def test_wis_respects_gap_between_sessions():
    a, b, c = Slot(1, h(0), h(2), 5), Slot(2, h(1), h(3), 6), Slot(3, h(2), h(4), 5)
    assert [s.key for s in weighted_interval_schedule([a, b, c], timedelta(minutes=15))] == [2]


def test_wis_always_keeps_locked_sessions():
    a, b, c = Slot(1, h(0), h(2), 90), Slot(2, h(1), h(3), 10, locked=True), Slot(3, h(3), h(4), 50)
    assert [s.key for s in weighted_interval_schedule([a, b, c])] == [2, 3]


def test_find_conflicts_lists_both_sides():
    a, b, c = Slot(1, h(0), h(2), 1), Slot(2, h(1), h(3), 1), Slot(3, h(3), h(4), 1)
    assert find_conflicts([a, b, c]) == {1: [2], 2: [1]}


# ---------- fixture: overlapping sessions ----------
@pytest.fixture()
def plan(db):
    """A(10-11, AI+ML) B(10:30-11:30, Robotics) C(11-12, AI) D(13-14, ML) in one published event."""
    uid = uuid.uuid4().hex[:6]
    ai, ml, rob = (Interest(name=f"{n} {uid}", group_name="Technology") for n in ("AI", "ML", "Robotics"))
    org = make_user(db, Role.ORGANIZER)
    day = (datetime.now(UTC) + timedelta(days=5)).replace(hour=0, minute=0, second=0, microsecond=0)
    at = lambda hh, mm=0: day + timedelta(hours=hh, minutes=mm)  # noqa: E731
    event = Event(organizer_id=org.id, title="Plan Fest", starts_at=at(8), ends_at=at(20), **admin_approval(db))
    room = Room(event=event, name="Hall", capacity=50)
    mk = lambda title, a, b, tags: Session(event=event, room=room, title=title, session_type="Talk",  # noqa: E731
                                           category="Technology", starts_at=a, ends_at=b, capacity=50, tags=tags)
    sessions = {"A": mk("A", at(10), at(11), [ai, ml]), "B": mk("B", at(10, 30), at(11, 30), [rob]),
                "C": mk("C", at(11), at(12), [ai]), "D": mk("D", at(13), at(14), [ml])}
    db.add_all([ai, ml, rob, event, *sessions.values()])
    db.commit()
    attendee = make_user(db, Role.ATTENDEE)
    return {"attendee": attendee, "s": sessions, "interests": [ai.id, ml.id, rob.id]}


def _setup(client, plan, keys):
    a = plan["attendee"]
    client.put(f"/api/attendees/{a.id}/interests", json={"interest_ids": plan["interests"]}, headers=auth(a))
    for k in keys:
        r = client.post(f"/api/attendees/{a.id}/schedule", json={"session_id": plan["s"][k].id}, headers=auth(a))
        assert r.status_code == 201, r.text
    return a


def _titles(items):
    return sorted(x["title"] for x in items)


# ---------- endpoints ----------
def test_add_uses_feature1_score_and_reports_conflicts(client, plan):
    a = _setup(client, plan, ["A"])
    r = client.post(f"/api/attendees/{a.id}/schedule", json={"session_id": plan["s"]["B"].id}, headers=auth(a)).json()
    assert r["conflicts_with"] == [{"session_id": plan["s"]["A"].id, "title": "A"}]
    view = client.get(f"/api/attendees/{a.id}/schedule", headers=auth(a)).json()
    scores = {x["title"]: x["preference_score"] for x in view["items"]}
    assert scores["A"] > scores["B"] > 0                        # 2 of 3 interests vs 1 of 3
    assert view["summary"]["conflicts"] == 2


def test_optimize_keeps_best_combination_and_explains_drops(client, plan):
    a = _setup(client, plan, ["A", "B", "C"])
    r = client.post(f"/api/attendees/{a.id}/schedule/optimize", json={}, headers=auth(a)).json()
    assert _titles(x for x in r["items"] if x["in_timetable"]) == ["A", "C"]
    (dropped,) = r["dropped"]
    assert dropped["title"] == "B" and "more value in total" in dropped["reason"]
    assert r["summary"]["in_timetable"] == 2


def test_optimize_with_walking_gap(client, plan):
    a = _setup(client, plan, ["A", "B", "C"])
    r = client.post(f"/api/attendees/{a.id}/schedule/optimize", json={"min_gap_minutes": 15}, headers=auth(a)).json()
    assert _titles(x for x in r["items"] if x["in_timetable"]) == ["A"]   # A ends 11:00, C starts 11:00


def test_registered_session_is_added_locked_and_wins(client, plan):
    a = _setup(client, plan, ["A", "C"])
    b = plan["s"]["B"]
    assert client.post(f"/api/sessions/{b.id}/registrations", headers=auth(a)).status_code == 201
    view = client.get(f"/api/attendees/{a.id}/schedule", headers=auth(a)).json()
    item = next(x for x in view["items"] if x["title"] == "B")
    assert item["locked"] and item["source"] == "registration"     # added by the REGISTRATION_CREATED subscriber

    r = client.post(f"/api/attendees/{a.id}/schedule/optimize", json={}, headers=auth(a)).json()
    assert _titles(x for x in r["items"] if x["in_timetable"]) == ["B"]
    assert all("you registered for" in d["reason"] for d in r["dropped"])

    assert client.delete(f"/api/attendees/{a.id}/schedule/{b.id}", headers=auth(a)).status_code == 409
    client.delete(f"/api/sessions/{b.id}/registrations", headers=auth(a))
    view = client.get(f"/api/attendees/{a.id}/schedule", headers=auth(a)).json()
    assert "B" not in _titles(view["items"])                       # removed again on cancellation


def test_cancelled_session_leaves_the_timetable(client, db, plan):
    a = _setup(client, plan, ["A", "D"])
    client.post(f"/api/attendees/{a.id}/schedule/optimize", json={}, headers=auth(a))
    d = plan["s"]["D"]
    org_id = db.get(Event, d.event_id).organizer_id
    client.post(f"/api/organizer/sessions/{d.id}/cancel", headers={"X-User-Id": str(org_id)})
    view = client.get(f"/api/attendees/{a.id}/schedule", headers=auth(a)).json()
    item = next(x for x in view["items"] if x["title"] == "D")
    assert item["in_timetable"] is False and item["available"] is False
    r = client.post(f"/api/attendees/{a.id}/schedule/optimize", json={}, headers=auth(a)).json()
    assert "cancelled" in next(x for x in r["dropped"] if x["title"] == "D")["reason"]


def test_suggestions_fill_free_time_without_clashes(client, plan):
    a = _setup(client, plan, ["A", "B", "C"])
    client.post(f"/api/attendees/{a.id}/schedule/optimize", json={}, headers=auth(a))
    suggestions = client.get(f"/api/attendees/{a.id}/schedule/suggestions", headers=auth(a)).json()
    assert [s["title"] for s in suggestions] == ["D"]
    assert suggestions[0]["match_score"] > 0 and suggestions[0]["why"]


def test_optimize_needs_saved_sessions(client, plan):
    a = plan["attendee"]
    assert client.post(f"/api/attendees/{a.id}/schedule/optimize", json={}, headers=auth(a)).status_code == 400


def test_after_optimizing_timetable_has_no_overlaps_and_fitting_adds_join_it(client, plan):
    a = _setup(client, plan, ["A", "B", "C"])
    r = client.post(f"/api/attendees/{a.id}/schedule/optimize", json={}, headers=auth(a)).json()
    assert r["summary"]["timetable_overlaps"] == 0 and r["summary"]["conflicts"] == 3
    b = next(x for x in r["items"] if x["title"] == "B")
    assert _titles(b["clashes_with_timetable"]) == ["A", "C"]

    client.post(f"/api/attendees/{a.id}/schedule", json={"session_id": plan["s"]["D"].id}, headers=auth(a))
    view = client.get(f"/api/attendees/{a.id}/schedule", headers=auth(a)).json()
    assert _titles(x for x in view["items"] if x["in_timetable"]) == ["A", "C", "D"]   # D fits -> joins


def test_registering_after_optimizing_rebuilds_the_timetable(client, plan):
    a = _setup(client, plan, ["A", "B", "C"])
    client.post(f"/api/attendees/{a.id}/schedule/optimize", json={}, headers=auth(a))
    client.post(f"/api/sessions/{plan['s']['B'].id}/registrations", headers=auth(a))
    view = client.get(f"/api/attendees/{a.id}/schedule", headers=auth(a)).json()
    assert _titles(x for x in view["items"] if x["in_timetable"]) == ["B"]
    assert view["summary"]["timetable_overlaps"] == 0


# ---------- attendee priorities (PDF: "the attendee can manually override or change priorities") ----------
def _optimize(client, a):
    r = client.post(f"/api/attendees/{a.id}/schedule/optimize", json={}, headers=auth(a))
    assert r.status_code == 200, r.text
    return r.json()


def _prio(client, a, s, p):
    return client.patch(f"/api/attendees/{a.id}/schedule/{s.id}", json={"priority": p}, headers=auth(a))


def test_must_attend_overrides_the_scores(client, plan):
    a = _setup(client, plan, "ABC")
    kept = _titles(x for x in _optimize(client, a)["items"] if x["in_timetable"])
    assert "B" not in kept                                   # B (Robotics only) loses on score
    r = _prio(client, a, plan["s"]["B"], "must")
    assert r.status_code == 200 and r.json()["in_timetable"] is True     # timetable rebuilt at once
    view = client.get(f"/api/attendees/{a.id}/schedule", headers=auth(a)).json()
    kept = _titles(x for x in view["items"] if x["in_timetable"])
    assert "B" in kept and "A" not in kept and "C" not in kept           # both clash with B
    dropped = {x["title"]: x["reason"] for x in _optimize(client, a)["dropped"]}
    assert "must attend" in dropped["A"]


def test_high_and_low_priority_change_the_weights(client, plan):
    a = _setup(client, plan, "AB")
    items = {x["title"]: x for x in client.get(f"/api/attendees/{a.id}/schedule", headers=auth(a)).json()["items"]}
    assert items["A"]["preference_score"] > items["B"]["preference_score"]
    assert _titles(x for x in _optimize(client, a)["items"] if x["in_timetable"]) == ["A"]
    _prio(client, a, plan["s"]["A"], "low")
    _prio(client, a, plan["s"]["B"], "high")
    items = {x["title"]: x for x in client.get(f"/api/attendees/{a.id}/schedule", headers=auth(a)).json()["items"]}
    assert items["A"]["weight"] == round(max(items["A"]["preference_score"], 1) * 0.5, 2)
    assert items["B"]["weight"] == round(max(items["B"]["preference_score"], 1) * 2.0, 2)
    if items["B"]["weight"] > items["A"]["weight"]:
        assert items["B"]["in_timetable"] and not items["A"]["in_timetable"]


def test_priority_validation_and_ownership(client, db, plan):
    a = _setup(client, plan, "A")
    assert _prio(client, a, plan["s"]["A"], "urgent").status_code == 422
    assert _prio(client, a, plan["s"]["D"], "high").status_code == 404           # not in the schedule
    other = make_user(db, Role.ATTENDEE)
    assert client.patch(f"/api/attendees/{a.id}/schedule/{plan['s']['A'].id}", json={"priority": "high"},
                        headers=auth(other)).status_code == 403


def test_full_session_you_did_not_register_for_is_left_out(client, db, plan):
    a = _setup(client, plan, "AD")
    d = plan["s"]["D"]
    d.capacity = 1
    db.commit()
    client.post(f"/api/sessions/{d.id}/registrations", headers=auth(make_user(db, Role.ATTENDEE)))   # last seat
    res = _optimize(client, a)
    item = next(x for x in res["items"] if x["title"] == "D")
    assert item["available"] and not item["attendable"] and not item["in_timetable"]
    assert next(x for x in res["dropped"] if x["title"] == "D")["reason"].startswith("Fully booked")
    sugg = client.get(f"/api/attendees/{a.id}/schedule/suggestions?limit=20", headers=auth(a)).json()
    assert d.id not in [x["session_id"] for x in sugg]
