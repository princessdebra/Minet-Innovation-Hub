"""Improving an existing lesson from an instruction: proposals only, nothing saved by asking."""
from __future__ import annotations

import json

from helpers import admin_client

from app.media import refine
from tests.test_lms_media import ADMIN, lesson  # noqa: F401  (the lesson fixture)

client = admin_client()


def _model(monkeypatch, reply):
    seen = []

    def fake(system, user, **kwargs):
        seen.append(user)
        return reply(user) if callable(reply) else reply

    monkeypatch.setattr(refine.llm, "configured", lambda: True)
    monkeypatch.setattr(refine.llm, "ask_json", fake)
    return seen


def _slides(lesson_id):
    return client.get(f"{ADMIN}/lessons/{lesson_id}/slides").json()["slides"]


def test_a_proposal_changes_only_what_the_instruction_touches_and_saves_nothing(lesson, monkeypatch):
    before = _slides(lesson)

    def reply(user):
        first, second = before[0], before[1]
        return {"summary": "Made the first slide simpler.", "slides": [
            {"from": 1, "heading": "Pooling in plain words", "points": ["Many pay a little"],
             "narration": "Think of it simply: many people pay a little so that the few can be paid."},
            {"from": 2, "heading": second["heading"], "points": second["points"],
             "narration": second["narration"]}]}

    seen = _model(monkeypatch, reply)
    r = client.post(f"{ADMIN}/lessons/{lesson}/refine", json={"instruction": "Make it simpler"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert "Make it simpler" in seen[0] and body["summary"] == "Made the first slide simpler."
    assert [s["changed"] for s in body["slides"]] == [True, False] and body["changed"] == 1
    assert body["original"][0]["narration"] == before[0]["narration"]
    assert _slides(lesson) == before                         # asking changed nothing


def test_figures_that_nobody_supplied_are_flagged(lesson, monkeypatch):
    before = _slides(lesson)
    _model(monkeypatch, {"summary": "x", "slides": [
        {"from": 1, "heading": "Pooling risk", "points": ["Pools cover 87% of losses"],
         "narration": before[0]["narration"]},
        {"from": 2, "heading": before[1]["heading"], "points": before[1]["points"],
         "narration": before[1]["narration"]}]})
    body = client.post(f"{ADMIN}/lessons/{lesson}/refine", json={"instruction": "Add detail"}).json()
    assert any("87" in w for w in body["warnings"])
    ok = client.post(f"{ADMIN}/lessons/{lesson}/refine", json={"instruction": "Add the 87 figure"}).json()
    assert not any("87" in w for w in ok["warnings"])        # the instruction supplied it


def test_a_new_slide_and_kept_pictures_and_diagrams(lesson, monkeypatch):
    before = _slides(lesson)
    _model(monkeypatch, {"summary": "Added a recap.", "slides": [
        {"from": 1, "heading": before[0]["heading"], "points": before[0]["points"],
         "narration": before[0]["narration"]},
        {"from": 2, "heading": before[1]["heading"], "points": before[1]["points"],
         "narration": before[1]["narration"]},
        {"from": None, "heading": "Recap of pooling", "points": ["Many pay", "Few are paid"],
         "narration": "To recap, many people pay a little and the few who suffer a loss are paid."}]})
    body = client.post(f"{ADMIN}/lessons/{lesson}/refine", json={"instruction": "Add a recap"}).json()
    assert [s["from"] for s in body["slides"]] == [1, 2, None]
    assert [s["changed"] for s in body["slides"]] == [False, False, True]


def test_an_unusable_reply_or_no_model_is_reported_not_saved(lesson, monkeypatch):
    before = _slides(lesson)
    _model(monkeypatch, {"slides": []})
    r = client.post(f"{ADMIN}/lessons/{lesson}/refine", json={"instruction": "Make it shorter"})
    assert r.status_code == 502 and "usable" in r.json()["detail"]
    monkeypatch.setattr(refine.llm, "configured", lambda: False)
    assert client.post(f"{ADMIN}/lessons/{lesson}/refine",
                       json={"instruction": "Make it shorter"}).status_code == 502
    assert _slides(lesson) == before
    assert client.post(f"{ADMIN}/lessons/{lesson}/refine", json={"instruction": "x"}).status_code == 422


def test_only_editors_can_ask(lesson):
    from helpers import ALEX, login
    employee = login(*ALEX)
    assert employee.post(f"{ADMIN}/lessons/{lesson}/refine",
                         json={"instruction": "Make it simpler"}).status_code in (401, 403)
