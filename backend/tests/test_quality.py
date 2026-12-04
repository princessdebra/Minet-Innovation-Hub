"""Quiz source check and lesson illustrations. The review model and Gemini are mocked:
nothing external is called."""
from __future__ import annotations

import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.db import SessionLocal
from app.integrations import gemini_image
from app.lms_models import AssessmentQuestion, ContentBlock, MediaAsset, MediaJob
from app.main import app
from app.media import illustrate, narration, probe
from app.quality import llm, quiz_check
from app.storage import get_storage
from tests.test_lms_media import _run_worker, lesson, needs_ffmpeg  # noqa: F401

from helpers import admin_client  # noqa: E402

client = admin_client()   # Super admin: these tests exercise the authoring tools
ADMIN = "/api/lms/admin"
SOURCE = ("The claims lifecycle has these stages: Notification, Registration, Documentation, "
          "Assessment, Decision, Settlement.\nExcess: the first part of each claim that the "
          "insured pays themselves.")
RIGHT = "Notification, Registration, Documentation, Assessment, Decision, Settlement"


def _course_of(lesson_id):
    from app.lms_models import CourseModule, Lesson
    with SessionLocal() as db:
        return db.get(CourseModule, db.get(Lesson, lesson_id).module_id).course_id


def _setup(lesson_id, marked=("b",), sensitivity="internal"):
    course_id = _course_of(lesson_id)
    r = client.post(f"{ADMIN}/courses/{course_id}/materials",
                    files={"file": ("claims.txt", SOURCE.encode(), "text/plain")},
                    data={"sensitivity": sensitivity})
    assert r.status_code == 201, r.text
    r = client.post(f"{ADMIN}/courses/{course_id}/assessments", json={
        "title": "Quiz", "is_published": True, "questions": [{
            "prompt": "Which lists the claim stages in order?", "kind": "single",
            "options": [{"id": "a", "text": RIGHT},
                        {"id": "b", "text": "Notification, Payment, Settlement"}],
            "correct": list(marked)}]})
    assert r.status_code == 201, r.text
    return course_id, r.json()


def _model(a=("correct", "Notification, Registration, Documentation, Assessment, Decision, Settlement"),
           b=("incorrect", ""), seen=None):
    def fake(system, user, **kwargs):
        if seen is not None:
            seen.append(user)
        return {"questions": [{"n": 1, "options": {
            "a": {"verdict": a[0], "quote": a[1]}, "b": {"verdict": b[0], "quote": b[1]}}}]}
    return fake


@pytest.fixture
def review(monkeypatch):
    monkeypatch.setattr(llm, "configured", lambda: True)
    monkeypatch.setattr(llm, "model", lambda: "fake-model")

    def use(fake):
        monkeypatch.setattr(llm, "ask_json", fake)
    return use


def _check(course_id):
    assert client.post(f"{ADMIN}/courses/{course_id}/quiz-check").status_code == 202
    _run_worker()


def _question(course_id):
    return client.get(f"{ADMIN}/courses/{course_id}").json()["assessments"][0]["questions"][0]


def test_a_wrong_marked_answer_is_flagged_and_blocks_publishing(lesson, review):
    course_id, _ = _setup(lesson)
    seen = []
    review(_model(seen=seen))
    _check(course_id)
    check = _question(course_id)["source_check"]
    assert check["status"] == "mismatch" and check["documents_answer"] == [RIGHT]
    assert SOURCE.split("\n")[0] in seen[0]
    assert "correct\": " not in seen[0] and "marked" not in seen[0].lower()   # blind check
    r = client.post(f"{ADMIN}/courses/{course_id}/publish", json={"acknowledged_ai_review": True})
    assert r.status_code == 422 and "did not match" in r.json()["detail"]["errors"]["quiz"]


def test_a_right_answer_with_a_real_quote_is_supported(lesson, review):
    course_id, _ = _setup(lesson, marked=("a",))
    review(_model())
    _check(course_id)
    assert _question(course_id)["source_check"]["status"] == "supported"


def test_an_invented_quote_is_not_trusted(lesson, review):
    course_id, _ = _setup(lesson, marked=("a",))
    review(_model(a=("correct", "The stages are written in the company handbook on page nine")))
    _check(course_id)
    assert _question(course_id)["source_check"]["status"] == "unverified"


def test_a_claim_the_documents_do_not_settle_is_unsupported(lesson, review):
    course_id, _ = _setup(lesson)
    review(_model(a=("incorrect", ""), b=("not_in_source", "")))
    _check(course_id)
    assert _question(course_id)["source_check"]["status"] == "unsupported"


def test_saving_unchanged_keeps_the_flag_and_fixing_clears_it(lesson, review):
    course_id, assessment = _setup(lesson)
    review(_model())
    _check(course_id)
    body = client.get(f"{ADMIN}/courses/{course_id}").json()["assessments"][0]
    payload = {"title": body["title"], "is_published": True, "questions": [
        {k: q[k] for k in ("prompt", "kind", "options", "correct", "marks", "explanation")}
        for q in body["questions"]]}
    client.put(f"{ADMIN}/assessments/{assessment['id']}", json=payload)
    assert _question(course_id)["source_check"]["status"] == "mismatch"    # save is not a bypass
    payload["questions"][0]["correct"] = ["a"]
    client.put(f"{ADMIN}/assessments/{assessment['id']}", json=payload)
    assert _question(course_id)["source_check"] is None                    # changed: re-check


def test_an_administrator_can_keep_a_flagged_answer(lesson, review):
    course_id, _ = _setup(lesson)
    review(_model())
    _check(course_id)
    qid = _question(course_id)["id"]
    r = client.post(f"{ADMIN}/questions/{qid}/confirm").json()
    assert r["source_check"]["status"] == "confirmed" and r["source_check"]["was"] == "mismatch"
    _check(course_id)                                                      # stays confirmed
    assert _question(course_id)["source_check"]["status"] == "confirmed"
    with SessionLocal() as db:
        assert quiz_check.blocking_questions(db, course_id) == []


def test_confidential_documents_are_never_sent_to_the_review_model(lesson, review):
    course_id, _ = _setup(lesson, sensitivity="confidential")
    sent = []
    review(_model(seen=sent))
    _check(course_id)
    assert sent == []
    with SessionLocal() as db:
        job = db.query(MediaJob).filter_by(course_id=course_id, kind="quiz_check").one()
        assert job.status == "failed" and "no readable source" in job.last_error


def test_quotes_must_really_be_in_the_documents():
    words = quiz_check._words("| Motor | Claim form, driving licence, logbook copy |")
    assert quiz_check.quote_found("Claim form, driving licence", words)
    assert quiz_check.quote_found("Motor ... logbook copy", words)
    assert not quiz_check.quote_found("a passport photograph is needed", words)
    assert not quiz_check.quote_found("", words)


# ------------------------------------------------------------------- illustrations ----

def _png(size=(800, 500), colour=(226, 26, 34)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, colour).save(out, "PNG")
    return out.getvalue()


def test_only_lessons_that_need_a_picture_are_suggested(lesson, review):
    review(lambda s, u, **k: {"needed": False, "reason": "A short definition.", "scene": "",
                              "concept": "", "caption": ""})
    r = client.post(f"{ADMIN}/lessons/{lesson}/illustration/suggest").json()
    assert r["needed"] is False and r["prompt"] == ""
    review(lambda s, u, **k: {"needed": True, "reason": "Money flows.", "concept": "Pooling",
                              "scene": "coins from many people into one jar", "caption": "A pool"})
    course_id = _course_of(lesson)
    assert client.post(f"{ADMIN}/courses/{course_id}/illustrations/plan").status_code == 202
    _run_worker()
    jobs = client.get(f"{ADMIN}/courses/{course_id}/media-jobs").json()["jobs"]
    plan = next(j for j in jobs if j["kind"] == "plan_illustrations")
    assert plan["suggestions"][0]["lesson_id"] == lesson
    assert "no text" in plan["suggestions"][0]["prompt"].lower()
    assert not any(j["kind"] == "gemini_image" for j in jobs)      # planning spends nothing


@needs_ffmpeg
def test_an_uploaded_picture_goes_into_the_lesson_and_the_video(lesson):
    client.post(f"{ADMIN}/lessons/{lesson}/video/assemble")
    _run_worker()
    r = client.post(f"{ADMIN}/lessons/{lesson}/illustration/upload",
                    files={"file": ("pool.png", _png(), "image/png")},
                    data={"caption": "Many pay in, few are paid"})
    assert r.status_code == 201, r.text
    assert client.get(f"{ADMIN}/lessons/{lesson}").json()["video_updating"] is True
    _run_worker()
    with SessionLocal() as db:
        blocks = narration.lesson_blocks(db, lesson)
        types = [b.block_type for b in blocks]
        assert types.index("image") == types.index("rich_text") + 1
        job = db.query(MediaJob).filter_by(lesson_id=lesson, kind="assemble_video") \
            .order_by(MediaJob.id.desc()).first()
        assert job.status == "completed", job.last_error
        video = get_storage().path(db.get(MediaAsset, job.output_asset_id).storage_key)
        # the picture is on one of the narration slides
        import subprocess
        slides = narration.script_block(blocks).data["deck"]["slides"]
        number = next(i for i, slide in enumerate(slides) if slide["picture"])
        video_block = next(b for b in blocks if b.block_type == "video")
        start = video_block.data["chapters"][number + 1]["start"]
        frame = subprocess.run([probe.FFMPEG, "-v", "error", "-ss", str(start + 0.5),
                                "-i", str(video), "-frames:v", "1", "-f", "image2pipe",
                                "-vcodec", "png", "pipe:1"], capture_output=True, check=True).stdout
        area = Image.open(io.BytesIO(frame)).convert("RGB").crop((100, 230, 1180, 620))
        red = sum(1 for r, g, b in area.getdata() if r > 180 and g < 80)
        assert red > 5000, red


def test_bad_images_are_refused(lesson):
    for name, data in (("x.png", b"not an image"), ("tiny.png", _png((20, 20)))):
        r = client.post(f"{ADMIN}/lessons/{lesson}/illustration/upload",
                        files={"file": (name, data, "image/png")})
        assert r.status_code == 422, name


@pytest.fixture
def gemini(monkeypatch):
    monkeypatch.setenv("GEMINI_IMAGE_ENABLED", "true")
    monkeypatch.setenv("GEMINI_IMAGE_DAILY_LIMIT", "2")
    calls = []

    def fake(prompt):
        calls.append(prompt)
        return _png(), "image/png"

    monkeypatch.setattr(gemini_image, "generate", fake)
    return calls


PROMPT = "A flat illustration of coins flowing from many people into one jar. No text."


def _ask(lesson_id, prompt=PROMPT):
    return client.post(f"{ADMIN}/lessons/{lesson_id}/illustration/gemini",
                       json={"prompt": prompt, "caption": "A pool"})


def test_a_zero_limit_blocks_gemini_images(lesson, monkeypatch, gemini):
    monkeypatch.setenv("GEMINI_IMAGE_DAILY_LIMIT", "0")
    assert _ask(lesson).status_code == 422 and gemini == []


def test_a_gemini_image_waits_for_approval_and_is_marked_for_review(lesson, gemini):
    job = _ask(lesson).json()
    assert job["status"] == "pending_approval"
    _run_worker()
    assert gemini == []
    client.post(f"{ADMIN}/media-jobs/{job['id']}/approve")
    _run_worker()
    assert gemini == [PROMPT]
    with SessionLocal() as db:
        block = db.query(ContentBlock).filter_by(lesson_id=lesson, block_type="image").one()
        assert block.needs_review and block.data["image_source"] == "gemini"


def test_a_failed_gemini_call_is_not_repeated_without_a_new_approval(lesson, monkeypatch, gemini):
    def broken(prompt):
        gemini.append(prompt)
        raise gemini_image.GeminiImageError("busy", retryable=True)

    monkeypatch.setattr(gemini_image, "generate", broken)
    job = _ask(lesson).json()
    client.post(f"{ADMIN}/media-jobs/{job['id']}/approve")
    _run_worker()
    assert len(gemini) == 1
    retried = client.post(f"{ADMIN}/media-jobs/{job['id']}/retry").json()
    assert retried["status"] == "pending_approval"
    _run_worker()
    assert len(gemini) == 1


def test_the_free_tier_refusal_is_explained(monkeypatch):
    import httpx

    class Reply:
        status_code, text = 429, ""
        headers = {"content-type": "application/json"}

        def json(self):
            return {"error": {"message": "Quota exceeded ... free_tier_requests, limit: 0, model: x"}}

    monkeypatch.setenv("GEMINI_IMAGE_API_KEY", "k")
    monkeypatch.setattr(httpx, "post", lambda *a, **k: Reply())
    with pytest.raises(gemini_image.GeminiImageError, match="Enable billing"):
        gemini_image.generate("a picture")


def test_a_suggestion_disappears_once_the_lesson_has_a_picture(lesson, review):
    review(lambda s, u, **k: {"needed": True, "reason": "Money flows.", "concept": "Pooling",
                              "scene": "coins into one jar", "caption": "A pool"})
    course_id = _course_of(lesson)
    client.post(f"{ADMIN}/courses/{course_id}/illustrations/plan")
    _run_worker()

    def waiting():
        jobs = client.get(f"{ADMIN}/courses/{course_id}/media-jobs").json()["jobs"]
        return [s["lesson_id"] for j in jobs if j["kind"] == "plan_illustrations"
                for s in j["suggestions"]]

    assert waiting() == [lesson]
    client.post(f"{ADMIN}/lessons/{lesson}/illustration/upload",
                files={"file": ("p.png", _png(), "image/png")})
    assert waiting() == []
    with SessionLocal() as db:                      # picture removed: the idea returns
        db.query(ContentBlock).filter_by(lesson_id=lesson, block_type="image").delete()
        db.commit()
    assert waiting() == [lesson]
