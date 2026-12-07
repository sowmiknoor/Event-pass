"""Feature 3 AI parts: TF-IDF text matching (scikit-learn) and Gemini icebreakers."""
import json
import uuid

import httpx
import pytest

from app.models import AttendeeInterest, Interest
from app.models.enums import Role
from app.services import icebreaker as ice
from app.services.integrations import gemini
from tests.conftest import auth, make_user


@pytest.fixture()
def topics(db):
    uid = uuid.uuid4().hex[:6]
    t = {n: Interest(name=f"{n} {uid}", group_name="Technology") for n in ("AI", "Design", "Finance")}
    db.add_all(t.values())
    db.commit()
    return t


@pytest.fixture(autouse=True)
def fresh_cache():
    ice._cache.clear()
    yield
    ice._cache.clear()


def person(client, db, topics, interests=(), headline=None, bio=None, skills=(), goals=(), linkedin=None):
    u = make_user(db, Role.ATTENDEE)
    u.phone = "01999999999"
    for n in interests:
        db.add(AttendeeInterest(user_id=u.id, interest_id=topics[n].id))
    db.commit()
    r = client.put(f"/api/attendees/{u.id}/networking/profile", headers=auth(u), json={
        "opted_in": True, "headline": headline, "bio": bio, "skills": list(skills), "goals": list(goals),
        "linkedin_url": linkedin})
    assert r.status_code == 200, r.text
    return u


def matches(client, u):
    return {m["user_id"]: m for m in client.get(f"/api/attendees/{u.id}/networking/matches?limit=50",
                                                headers=auth(u)).json()["matches"]}


# ---------- TF-IDF ----------
def test_similar_bios_match_without_any_shared_tags(client, db, topics):
    me = person(client, db, topics, ["Design"], headline="CSE student",
                bio="I build computer vision models for medical imaging and love deep learning.")
    radiologist = person(client, db, topics, ["Finance"], headline="Radiology researcher",
                         bio="Working on medical imaging with computer vision at a hospital.")
    marketer = person(client, db, topics, ["Finance"], headline="Marketing lead",
                      bio="I run social media campaigns for retail brands.")
    found = matches(client, me)
    m = found[radiologist.id]
    assert m["similarity"] == 0 and m["text_similarity"] > 0                     # matched by text alone
    assert "medical imaging" in m["shared_terms"] and "computer vision" in m["shared_terms"]
    assert marketer.id not in found


def test_text_similarity_breaks_ties_between_equal_profiles(client, db, topics):
    me = person(client, db, topics, ["AI"], bio="Research on reinforcement learning for robotics.")
    close = person(client, db, topics, ["AI"], bio="My thesis is reinforcement learning for warehouse robotics.")
    far = person(client, db, topics, ["AI"], bio="I enjoy painting and travel photography.")
    found = matches(client, me)
    assert found[close.id]["match_score"] > found[far.id]["match_score"]
    assert found[close.id]["similarity"] == found[far.id]["similarity"] == 100


def test_profiles_without_bios_still_work(client, db, topics):
    a = person(client, db, topics, ["AI"])
    b = person(client, db, topics, ["AI"], bio="the and of")                      # only stop words
    m = matches(client, a)[b.id]
    assert m["text_similarity"] == 0 and m["shared_terms"] == []


# ---------- icebreakers: template (no Gemini key) ----------
def test_icebreaker_without_key_uses_template_from_real_facts(client, db, topics, monkeypatch):
    monkeypatch.setattr(gemini.settings, "gemini_api_key", "")
    me = person(client, db, topics, ["AI"], goals=["Find a mentor"])
    other = person(client, db, topics, ["AI"], goals=["Mentor others"])
    r = client.get(f"/api/attendees/{me.id}/networking/matches/{other.id}/icebreaker", headers=auth(me)).json()
    assert r["source"] == "template" and r["ai_available"] is False
    assert topics["AI"].name in r["why"] and r["opener"].startswith(f"Hi {other.name.split()[0]}!")
    assert "advice" in r["opener"]                                                # complementary mentor goal


def test_icebreaker_requires_both_people_opted_in_and_matched(client, db, topics, monkeypatch):
    monkeypatch.setattr(gemini.settings, "gemini_api_key", "")
    me = person(client, db, topics, ["AI"])
    stranger = person(client, db, topics, ["Finance"])                            # nothing in common
    shy = make_user(db, Role.ATTENDEE)
    url = f"/api/attendees/{me.id}/networking/matches"
    assert client.get(f"{url}/{stranger.id}/icebreaker", headers=auth(me)).status_code == 404
    assert client.get(f"{url}/{shy.id}/icebreaker", headers=auth(me)).status_code == 404
    out = make_user(db, Role.ATTENDEE)
    assert client.get(f"/api/attendees/{out.id}/networking/matches/{me.id}/icebreaker",
                      headers=auth(out)).status_code == 403


# ---------- icebreakers: Gemini ----------
def test_gemini_icebreaker_used_cached_and_private(client, db, topics, monkeypatch):
    monkeypatch.setattr(gemini.settings, "gemini_api_key", "test-key")
    prompts = []

    def fake_generate(prompt, system=None, **kw):
        prompts.append((prompt, system, kw))
        return json.dumps({"why": "You both love AI.", "opener": "Hi! Want to talk about AI at the keynote?"})

    monkeypatch.setattr(gemini, "generate_text", fake_generate)
    me = person(client, db, topics, ["AI"], headline="ML student", linkedin="https://linkedin.com/in/me-secret")
    other = person(client, db, topics, ["AI"], bio="Private bio text", linkedin="https://linkedin.com/in/other-secret")
    url = f"/api/attendees/{me.id}/networking/matches/{other.id}/icebreaker"
    r = client.get(url, headers=auth(me)).json()
    assert r == {"user_id": other.id, "why": "You both love AI.", "opener": "Hi! Want to talk about AI at the keynote?",
                 "source": "gemini", "ai_available": True}
    prompt, system, kw = prompts[0]
    assert kw.get("json_mode") is True and "Never invent" in system
    for secret in (me.email, other.email, "01999999999", "linkedin.com", "secret"):
        assert secret not in prompt                                               # no contact details leave
    assert other.name.split()[0] in prompt and topics["AI"].name in prompt
    client.get(url, headers=auth(me))
    assert len(prompts) == 1                                                      # second call served from cache


def test_gemini_reply_wrapped_in_a_list_is_accepted(client, db, topics, monkeypatch):
    monkeypatch.setattr(gemini.settings, "gemini_api_key", "test-key")
    monkeypatch.setattr(gemini, "generate_text",
                        lambda *a, **k: json.dumps([{"why": "Shared AI focus.", "opener": "Hi! Coffee?"}]))
    me, other = person(client, db, topics, ["AI"]), person(client, db, topics, ["AI"])
    r = client.get(f"/api/attendees/{me.id}/networking/matches/{other.id}/icebreaker", headers=auth(me)).json()
    assert r["source"] == "gemini" and r["opener"] == "Hi! Coffee?"


@pytest.mark.parametrize("behaviour", ["bad_json", "missing_field", "http_error", "empty"])
def test_gemini_failures_fall_back_to_template(client, db, topics, monkeypatch, behaviour):
    monkeypatch.setattr(gemini.settings, "gemini_api_key", "test-key")

    def fake_generate(prompt, system=None, **kw):
        if behaviour == "http_error":
            raise httpx.ConnectError("network down")
        return {"bad_json": "not json at all", "missing_field": json.dumps({"why": "x"}),
                "empty": None}[behaviour]

    monkeypatch.setattr(gemini, "generate_text", fake_generate)
    me = person(client, db, topics, ["AI"])
    other = person(client, db, topics, ["AI"])
    r = client.get(f"/api/attendees/{me.id}/networking/matches/{other.id}/icebreaker", headers=auth(me))
    assert r.status_code == 200 and r.json()["source"] == "template" and r.json()["opener"]


def test_gemini_client_builds_the_documented_request(monkeypatch):
    """The real HTTP call is replaced; checks endpoint, key header, JSON mode and parsing."""
    monkeypatch.setattr(gemini.settings, "gemini_api_key", "k-123")
    monkeypatch.setattr(gemini.settings, "gemini_model", "gemini-2.5-flash")
    seen = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        seen.update(url=url, headers=headers, body=json)
        return httpx.Response(200, request=httpx.Request("POST", url), json={
            "candidates": [{"content": {"parts": [{"text": '{"why": "a", '}, {"text": '"opener": "b"}'}]}}]})

    monkeypatch.setattr(gemini.httpx, "post", fake_post)
    out = gemini.generate_text("hello", "be nice", json_mode=True)
    assert out == '{"why": "a", "opener": "b"}'
    assert seen["url"].endswith("/models/gemini-2.5-flash:generateContent")
    assert seen["headers"] == {"x-goog-api-key": "k-123"}
    assert seen["body"]["generationConfig"]["responseMimeType"] == "application/json"
    assert seen["body"]["systemInstruction"]["parts"][0]["text"] == "be nice"
    monkeypatch.setattr(gemini.settings, "gemini_api_key", "")
    assert gemini.generate_text("hello") is None                                  # no key -> no call


def test_gemini_client_retries_temporary_overload(monkeypatch):
    monkeypatch.setattr(gemini.settings, "gemini_api_key", "k")
    monkeypatch.setattr(gemini.time, "sleep", lambda s: None)
    replies = iter([503, 503, 200])
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        code = next(replies)
        calls.append(code)
        payload = {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]} if code == 200 else {"error": {}}
        return httpx.Response(code, request=httpx.Request("POST", url), json=payload)

    monkeypatch.setattr(gemini.httpx, "post", fake_post)
    assert gemini.generate_text("hi") == "ok" and calls == [503, 503, 200]

    monkeypatch.setattr(gemini.httpx, "post", lambda url, **kw: httpx.Response(
        503, request=httpx.Request("POST", url), json={}))
    with pytest.raises(httpx.HTTPStatusError):                                    # gives up after 3 tries
        gemini.generate_text("hi")
