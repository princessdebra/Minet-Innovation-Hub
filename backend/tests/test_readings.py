"""Readings after lesson videos, with a two-question activity that never blocks anyone."""
from __future__ import annotations

from helpers import ALEX, admin_client, login

from app.media import reading
from tests.test_lms import ADMIN, _add_lesson, _publish, course  # noqa: F401  (the course fixture)

client = admin_client()

BODY = ("Pooling spreads loss across many people so that no one carries it alone. " * 8)


def _data(**over):
    base = {"title": "How pooling works",
            "sections": [{"heading": "Why pools form", "paragraphs": [BODY, BODY],
                          "table": [["Term", "Meaning"], ["Pool", "Shared fund"]]},
                         {"heading": "Paying losses", "paragraphs": [BODY]}],
            "takeaways": ["Many pay a little"], "sources": ["handbook.pdf"],
            "questions": [
                {"prompt": "What does a pool do?", "options": ["Spreads loss", "Hides loss", "Creates loss"],
                 "correct": 0, "explanation": "A pool shares loss between many."},
                {"prompt": "Who pays a loss?", "options": ["The pool", "Nobody", "One person"],
                 "correct": 0, "explanation": "The pool pays."}]}
    return {**base, **over}


def test_clean_builds_a_well_formed_reading_and_rejects_bad_ones():
    data = reading.clean(_data())
    assert [q["correct"] for q in data["questions"]] == ["a", "a"]
    shuffled = {tuple(o["text"] for o in q["options"]) for _ in range(20)
                for q in reading.clean(_data(), shuffle=True)["questions"][:1]}
    assert len(shuffled) > 1
    for bad in ({"sections": []}, {"questions": _data()["questions"][:1]},
                {"questions": [{"prompt": "x", "options": ["a", "b"], "correct": 0}] * 2},
                {"questions": [{**_data()["questions"][0], "correct": 7}] * 2}):
        try:
            reading.clean(_data(**bad))
        except ValueError:
            continue
        raise AssertionError(bad)
    assert "<b>" not in reading.clean(_data(title="A <b>bold</b> title"))["title"]


def test_admin_saves_a_reading_and_learners_never_get_the_answers(course):
    _, lesson_id = _add_lesson(course["id"])
    _publish(course["id"])
    admin_body = _data()
    admin_body["questions"] = [
        {**q, "options": [{"id": "abc"[i], "text": t} for i, t in enumerate(q["options"])], "correct": "a"}
        for q in admin_body["questions"]]
    saved = client.put(f"{ADMIN}/lessons/{lesson_id}/reading", json=admin_body)
    assert saved.status_code == 200, saved.text
    assert client.get(f"{ADMIN}/lessons/{lesson_id}/reading").json()["reading"]["questions"][0]["correct"] == "a"

    learner = login(*ALEX)
    page = learner.get(f"/api/lms/lessons/{lesson_id}").json()
    block = next(b for b in page["lesson"]["blocks"] if b["block_type"] == "reading")
    assert "correct" not in str(block["data"]) and "explanation" not in str(block["data"])
    assert block["data"]["sections"][0]["table"]

    wrong = learner.post(f"/api/lms/lessons/{lesson_id}/reading/answer", json={"question_id": 1, "option": "b"}).json()
    assert wrong["correct"] is False and wrong["correct_option"] == "a"
    assert wrong["explanation"] == "A pool shares loss between many."
    # answers are saved: the first one is the score, and they come back with the lesson
    saved = learner.get(f"/api/lms/lessons/{lesson_id}").json()["reading_answers"]["1"]
    assert saved["option"] == "b" and saved["first_correct"] is False and saved["correct_option"] == "a"
    right = learner.post(f"/api/lms/lessons/{lesson_id}/reading/answer", json={"question_id": 1, "option": "a"}).json()
    assert right["correct"] is True and right["first_correct"] is False and right["attempts"] == 2
    again = learner.get(f"/api/lms/lessons/{lesson_id}").json()["reading_answers"]["1"]
    assert again["correct"] is True and again["first_correct"] is False
    assert learner.post(f"/api/lms/lessons/{lesson_id}/reading/answer",
                        json={"question_id": 9, "option": "a"}).status_code == 422
    # a wrong answer never holds the learner back
    assert learner.post(f"/api/lms/lessons/{lesson_id}/complete", json={}).json()["status"] == "completed"

    assert client.delete(f"{ADMIN}/lessons/{lesson_id}/reading").status_code == 204
    assert client.get(f"{ADMIN}/lessons/{lesson_id}/reading").json()["reading"] is None


def test_the_reading_adds_to_the_lesson_length(course):
    _, lesson_id = _add_lesson(course["id"])
    before = client.get(f"{ADMIN}/lessons/{lesson_id}").json()["lesson"]["estimated_minutes"]
    long = _data(sections=[{"heading": "Long", "paragraphs": [BODY] * 4}] * 4)
    body = {**long, "questions": _data()["questions"]}
    assert client.put(f"{ADMIN}/lessons/{lesson_id}/reading", json=body).status_code == 200
    after = client.get(f"{ADMIN}/lessons/{lesson_id}").json()["lesson"]["estimated_minutes"]
    assert after > before


def test_the_ai_draft_uses_the_lesson_and_source_excerpts_and_saves_nothing(course, monkeypatch):
    _, lesson_id = _add_lesson(course["id"])
    asked = []

    def fake(system, user, **kw):
        asked.append(user)
        return _data(sources=["handbook.pdf", "invented.pdf"])

    monkeypatch.setattr(reading.llm, "configured", lambda: True)
    monkeypatch.setattr(reading.llm, "ask_json", fake)
    monkeypatch.setattr(reading, "excerpts", lambda db, course_id, query: [("handbook.pdf", "Pools share losses.")])
    r = client.post(f"{ADMIN}/lessons/{lesson_id}/reading/draft", json={"focus": "claims"})
    assert r.status_code == 200, r.text
    assert "Pools share losses." in asked[0] and "FOCUS: claims" in asked[0]
    assert r.json()["reading"]["sources"] == ["handbook.pdf"] and r.json()["words"] > 250
    assert client.get(f"{ADMIN}/lessons/{lesson_id}/reading").json()["reading"] is None

    monkeypatch.setattr(reading.llm, "ask_json", lambda *a, **k: {"sections": []})
    assert client.post(f"{ADMIN}/lessons/{lesson_id}/reading/draft", json={}).status_code == 502
    monkeypatch.setattr(reading.llm, "configured", lambda: False)
    assert "write one by hand" in client.post(f"{ADMIN}/lessons/{lesson_id}/reading/draft", json={}).json()["detail"]


def test_excerpts_pick_the_passages_closest_to_the_lesson():
    chunks = reading._split("Pooling risk spreads losses across members.\n\n" + ("Unrelated catering notes. " * 80)
                            + "\n\nIntermediaries distribute pooled risk products.")
    assert len(chunks) >= 2
    assert reading._words("Pooling risk spreads") & reading._words(chunks[0])


def test_drafts_are_written_by_the_worker_and_survive_a_reload(course, monkeypatch):
    from app.db import SessionLocal
    from app.media import drafts
    _, lesson_id = _add_lesson(course["id"])
    monkeypatch.setattr(reading.llm, "configured", lambda: True)
    monkeypatch.setattr(reading.llm, "ask_json", lambda *a, **k: _data())
    monkeypatch.setattr(reading, "excerpts", lambda db, course_id, query: [])
    url = f"{ADMIN}/courses/{course['id']}/ai-drafts"
    made = client.post(url, json={"kind": "reading", "lesson_ids": [lesson_id], "text": "claims"})
    assert made.status_code == 201 and made.json()["queued"] == 1
    # asking again while one is waiting does not queue a second
    assert client.post(url, json={"kind": "reading", "lesson_ids": [lesson_id]}).json()["queued"] == 0
    assert client.get(url, params={"kind": "reading"}).json()["drafts"][0]["status"] == "queued"

    with SessionLocal() as db:
        while drafts.tick(db):
            pass
    got = client.get(url, params={"kind": "reading"}).json()["drafts"]
    assert got[0]["status"] == "ready" and got[0]["result"]["words"] > 250
    assert client.get(f"{ADMIN}/lessons/{lesson_id}/reading").json()["reading"] is None   # nothing saved yet

    assert client.post(f"{ADMIN}/ai-drafts/{got[0]['id']}/state", json={"state": "discarded"}).status_code == 200
    assert client.get(url, params={"kind": "reading"}).json()["drafts"] == []


def test_a_failed_draft_says_why_and_a_cancelled_one_is_not_written(course, monkeypatch):
    from app.db import SessionLocal
    from app.media import drafts
    _, lesson_id = _add_lesson(course["id"])
    monkeypatch.setattr(reading.llm, "configured", lambda: False)
    url = f"{ADMIN}/courses/{course['id']}/ai-drafts"
    client.post(url, json={"kind": "reading", "lesson_ids": [lesson_id]})
    with SessionLocal() as db:
        drafts.tick(db)
    d = client.get(url, params={"kind": "reading"}).json()["drafts"][0]
    assert d["status"] == "failed" and "write one by hand" in d["error"]
    client.post(f"{ADMIN}/ai-drafts/{d['id']}/state", json={"state": "discarded"})   # only ready ones can be decided
    client.post(url, json={"kind": "reading", "lesson_ids": [lesson_id]})
    assert client.post(f"{url}/cancel", params={"kind": "reading"}).json()["cancelled"] == 1
    assert client.post(url, json={"kind": "refine", "lesson_ids": [lesson_id], "text": "x"}).status_code == 422
