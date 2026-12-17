"""HTTP STUB tests: Minet's real client and worker against a local server.

The stub implements only routes verified in OpenMAIC's source:

    POST /api/materials                      raw bytes + x-material-filename
    POST /api/generate-classroom             {requirement, materialIds}
    GET  /api/generate-classroom/{jobId}     job view
    GET  /api/persistence/documents/{id}     the MaicDocument (raw body)
    GET  /api/persistence/assets/{id}/content  asset bytes
    POST /api/access-code/verify             {"code"} -> Set-Cookie openmaic_access
    middleware: when ACCESS_CODE is set, /api/* needs the openmaic_access cookie

It proves Minet's side. It does NOT prove a real OpenMAIC behaves this way; the
unverified items are listed in docs/openmaic-source-findings.md and covered by
tests/test_live_openmaic.py.
"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient  # noqa: F401
from helpers import admin_client
from sqlalchemy import select

from app import config
from app.db import SessionLocal
from app.integrations import openmaic
from app.jobs import tasks
from app.lms_models import ContentBlock, CourseModule, GenerationJob, Lesson
from app.main import app
from app.storage import get_storage
from tests import maic_fixtures as fx
from tests.test_lms import _delete_course

client = admin_client()
ADMIN = "/api/lms/admin"
ACCESS_TOKEN = "signed-token-123"
STATE: dict = {}


class StubOpenMAIC(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _send(self, status, payload, content_type="application/json", extra=None):
        body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _gate(self) -> bool:
        """middleware.ts: with ACCESS_CODE set, /api/* needs the cookie."""
        STATE.setdefault("seen", []).append(
            {"path": self.path, "x-access-code": self.headers.get("x-access-code"),
             "cookie": self.headers.get("cookie")})
        if not STATE.get("access_code"):
            return True
        if self.path.startswith("/api/access-code/") or self.path == "/api/health":
            return True
        if f"openmaic_access={ACCESS_TOKEN}" in (self.headers.get("cookie") or ""):
            return True
        self._send(401, {"success": False, "errorCode": "INVALID_REQUEST",
                         "error": "Access code required"})
        return False

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path == "/api/access-code/verify":
            STATE["verify_calls"] = STATE.get("verify_calls", 0) + 1
            if json.loads(raw or b"{}").get("code") != STATE.get("access_code"):
                return self._send(401, {"success": False, "errorCode": "INVALID_REQUEST",
                                        "error": "Invalid access code"})
            return self._send(200, {"success": True, "data": {"valid": True}},
                              extra={"Set-Cookie": f"openmaic_access={ACCESS_TOKEN}; Path=/"})
        if not self._gate():
            return
        if self.path == "/api/materials":
            STATE.setdefault("materials", []).append(self.headers.get("x-material-filename"))
            return self._send(201, {"materialId": f"mat-{len(STATE['materials'])}",
                                    "originalName": "x", "bytes": len(raw), "mime": "application/pdf",
                                    "mediaKind": "document", "extraction": "queued"})
        if self.path.startswith("/api/generation-runs/") and self.path.endswith("/retry"):
            STATE.setdefault("retries", []).append(self.path.split("/")[3])
            if STATE.get("retry_refused"):
                return self._send(409, {"success": False, "errorCode": "RUN_STATE_CONFLICT",
                                        "error": "The run is not paused"})
            STATE["pause_once"] = False
            return self._send(200, {"success": True, "state": "generating"})
        if self.path == "/api/generate-classroom":
            body = json.loads(raw or b"{}")
            STATE["requirement"], STATE["polls"] = body.get("requirement"), 0
            return self._send(202, {"success": True, "data": {
                "jobId": "run-1", "runId": "run-1", "status": "queued", "step": "queued",
                "progress": 0, "done": False}})
        self._send(404, {"error": {"code": "NOT_FOUND", "message": "no route"}})

    def do_PUT(self):
        if not self._gate():
            return
        if self.path == "/api/model-config":   # OpenMAIC 1.5.0: {revision, change}
            body = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"{}")
            if body.get("revision") != STATE.get("model_config_revision"):
                return self._send(409, {"error": {"code": "CONFLICT",
                                                  "message": "The settings changed; reload them"}})
            STATE.setdefault("llm_changes", []).append(body["change"])
            STATE["model_config_revision"] = (STATE.get("model_config_revision") or 0) + 1
            return self._send(200, {"revision": STATE["model_config_revision"]})
        self._send(404, {"error": {"code": "NOT_FOUND", "message": "no route"}})

    def do_GET(self):
        if not self._gate():
            return
        if self.path == "/api/model-config":
            return self._send(200, {"revision": STATE.get("model_config_revision"), "slots": []})
        if self.path.startswith("/api/generate-classroom/") and STATE.get("pause_once"):
            return self._send(200, {"success": True, "jobId": "job-1", "status": "failed",
                                    "step": "scene:2:actions", "progress": 70, "done": True,
                                    "retryable": True,
                                    "error": "scene:2:actions did not finish within 60 s"})
        if self.path.startswith("/api/generate-classroom/"):
            STATE["polls"] = STATE.get("polls", 0) + 1
            if STATE["polls"] < 2:
                return self._send(200, {"success": True, "data": {
                    "jobId": "run-1", "status": "running", "step": "generating_scenes",
                    "progress": 45, "done": False}})
            return self._send(200, {"success": True, "data": {
                "jobId": "run-1", "status": "succeeded", "step": "completed", "progress": 100,
                "done": True, "result": {"classroomId": STATE.get("stage_id", "stage-abc123"),
                                         "url": "/classroom/x", "scenesCount": 5}}})
        if self.path.startswith("/api/persistence/documents/"):
            if STATE.get("no_document"):
                return self._send(404, {"error": {"code": "DOCUMENT_NOT_FOUND", "message": "x"}})
            return self._send(200, STATE.get("document") or fx.document())
        if self.path.startswith("/api/persistence/assets/") and self.path.endswith("/content"):
            asset_id = self.path.split("/")[4]
            STATE.setdefault("asset_calls", []).append(asset_id)
            payload = fx.ASSETS.get(asset_id)
            if payload is None:
                return self._send(404, {"error": {"code": "ASSET_NOT_FOUND", "message": "x"}})
            return self._send(200, payload, content_type="application/octet-stream",
                              extra={"X-Asset-Revision": "1"})
        self._send(404, {"error": {"code": "ROUTE_NOT_FOUND", "message": "no route"}})


@pytest.fixture(scope="module")
def stub_server():
    server = HTTPServer(("127.0.0.1", 0), StubOpenMAIC)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    original = (config.OPENMAIC_BASE_URL, config.OPENMAIC_COOKIE, config.OPENMAIC_ACCESS_CODE)
    config.OPENMAIC_BASE_URL = f"http://127.0.0.1:{server.server_address[1]}"
    config.OPENMAIC_COOKIE = config.OPENMAIC_ACCESS_CODE = ""
    yield config.OPENMAIC_BASE_URL
    config.OPENMAIC_BASE_URL, config.OPENMAIC_COOKIE, config.OPENMAIC_ACCESS_CODE = original
    server.shutdown()
    server.server_close()


@pytest.fixture(autouse=True)
def reset(stub_server):
    STATE.clear()
    openmaic._ACCESS_TOKENS.clear()
    config.OPENMAIC_ACCESS_CODE = ""
    yield
    config.OPENMAIC_ACCESS_CODE = ""


@pytest.fixture
def course():
    response = client.post(f"{ADMIN}/courses", json={
        "title": "OpenMAIC generation (integration test)", "summary": "Created by a test.",
        "objectives": ["Understand triage"], "target_audience": "Claims team"})
    assert response.status_code == 201
    data = response.json()
    yield data
    _delete_course(data["id"])
    get_storage().delete_prefix(f"courses/{data['id']}")


def _queue(course_id: int, instructions="Build a short claims triage course.") -> int:
    queued = client.post(f"{ADMIN}/courses/{course_id}/generate",
                         json={"instructions": instructions, "material_ids": []})
    assert queued.status_code == 202, queued.text
    return queued.json()["id"]


def _drive(job_id: int, steps: int = 3) -> GenerationJob:
    with SessionLocal() as db:
        job = db.get(GenerationJob, job_id)
        for _ in range(steps):
            job.next_poll_at = None
            db.commit()
            tasks.advance(db, job)
            if job.status in ("imported", "failed") or job.step in ("awaiting_export", "awaiting_approval"):
                break
        db.refresh(job)
        db.expunge(job)
        return job


def test_worker_polls_a_running_job_again_on_schedule_not_after_the_stale_timeout(course, monkeypatch):
    """Regression: the worker kept its claim on an unfinished job, so each poll after
    the first waited 10 minutes (the stale-claim timeout) instead of next_poll_at.
    Found during the first live generation: Minet showed 15% while OpenMAIC was at 30%."""
    from app.jobs import worker

    # A real generation may be running in this database; the concurrency gate is not
    # what this test is about.
    monkeypatch.setattr(config, "OPENMAIC_MAX_ACTIVE_RUNS", 50)
    job_id = _queue(course["id"])
    handled = 0
    for _ in range(6):
        with SessionLocal() as db:
            job = db.get(GenerationJob, job_id)
            if job.status in ("imported", "failed"):
                break
            assert job.claimed_at is None, "claim was not released after the last step"
            job.next_poll_at = None          # the poll interval has elapsed
            db.commit()
        assert worker.tick(only_job_ids=[job_id]), "worker did not pick the running job up again"
        handled += 1
    with SessionLocal() as db:
        assert db.get(GenerationJob, job_id).status == "imported"
    assert handled >= 2


def test_a_database_deadlock_during_import_resumes_the_import_not_a_new_generation(
        course, monkeypatch):
    """Regression: a database deadlock while saving imported audio failed the whole
    job permanently. It must retry the import only -- never pay for a second generation."""
    from sqlalchemy.exc import OperationalError

    real = tasks.import_document
    calls = {"n": 0}

    def flaky(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            deadlock = Exception("deadlock detected")
            deadlock.sqlstate = "40P01"                      # PostgreSQL's deadlock_detected
            raise OperationalError("INSERT INTO lms_assets ...", {}, deadlock)
        return real(*args, **kwargs)

    monkeypatch.setattr(tasks, "import_document", flaky)
    job = _drive(_queue(course["id"]), steps=6)
    assert job.status == "imported", job.last_error
    assert calls["n"] == 2
    starts = [s for s in STATE["seen"] if s["path"] == "/api/generate-classroom"]
    assert len(starts) == 1


def test_http_full_generation_downloads_the_document_and_every_asset(course):
    material = client.post(
        f"{ADMIN}/courses/{course['id']}/materials",
        files={"file": ("handbook.pdf", b"%PDF-1.4 handbook", "application/pdf")},
        data={"sensitivity": "internal"}).json()
    queued = client.post(f"{ADMIN}/courses/{course['id']}/generate", json={
        "instructions": "Build a short course on claims triage.",
        "material_ids": [material["id"]]})
    assert queued.status_code == 202
    job = _drive(queued.json()["id"])

    assert job.status == "imported", job.last_error
    assert STATE["materials"] == ["handbook.pdf"]
    assert "Claims team" in STATE["requirement"]
    # every distinct downloadable asset was fetched through the verified route, once
    fetched = STATE["asset_calls"]
    assert sorted(set(fetched)) == sorted({fx.IMG, fx.VID, fx.AUD, fx.AUD2, fx.MISSING})
    assert fetched.count(fx.IMG) == 1

    report = job.import_report
    assert (report["lessons"], report["questions"]) == (5, 3)
    assert report["needs_review"] is True                 # the missing asset, interactive, PBL
    with SessionLocal() as db:
        assert db.get(type(job), job.id).status == "imported"
        titles = {l.title for m in db.scalars(select(CourseModule).where(
            CourseModule.course_id == course["id"])) for l in db.scalars(
                select(Lesson).where(Lesson.module_id == m.id))}
        assert "Why triage matters" in titles and "Claims simulator" in titles
        blocks = db.scalars(select(ContentBlock).join(Lesson).join(CourseModule).where(
            CourseModule.course_id == course["id"])).all()
        assert not any("ast_" in json.dumps(b.data) for b in blocks if not b.data.get("broken_media"))
    assert client.get(f"{ADMIN}/courses/{course['id']}").json()["status"] == "awaiting_review"


def test_http_single_user_mode_sends_no_credentials_at_all(course):
    job = _drive(_queue(course["id"]))
    assert job.status == "imported", job.last_error
    assert all(r["cookie"] is None and r["x-access-code"] is None for r in STATE["seen"])


def test_http_access_code_is_exchanged_for_the_cookie_never_a_header(course):
    STATE["access_code"] = "secret-code"
    config.OPENMAIC_ACCESS_CODE = "secret-code"
    job = _drive(_queue(course["id"]))
    assert job.status == "imported", job.last_error
    gated = [r for r in STATE["seen"] if not r["path"].startswith("/api/access-code/")]
    assert gated and all(f"openmaic_access={ACCESS_TOKEN}" in r["cookie"] for r in gated)
    assert all(r["x-access-code"] is None for r in STATE["seen"])
    assert STATE["verify_calls"] == 1                      # exchanged once, then reused


def test_http_a_wrong_access_code_fails_the_job_clearly(course):
    STATE["access_code"] = "right"
    config.OPENMAIC_ACCESS_CODE = "wrong"
    job = _drive(_queue(course["id"]))
    assert job.status == "failed"
    assert "OPENMAIC_ACCESS_CODE" in job.last_error


def test_http_missing_access_code_is_reported_not_swallowed(course):
    STATE["access_code"] = "right"            # gate on, but Minet has no code configured
    job = _drive(_queue(course["id"]))
    assert job.status == "failed" and "credentials" in job.last_error.lower()


def test_http_a_missing_document_falls_back_to_the_manual_export(course):
    STATE["no_document"] = True
    job = _drive(_queue(course["id"]))
    assert job.status == "generated" and job.step == "awaiting_export"
    assert "upload the export" in job.message
    assert client.get(f"{ADMIN}/courses/{course['id']}").json()["status"] == "awaiting_review"


def test_http_an_unrecognised_document_shape_falls_back_without_losing_the_job(course):
    STATE["document"] = {"something": "else"}
    job = _drive(_queue(course["id"]))
    assert job.status == "generated" and job.step == "awaiting_export"
    assert "not recognised" in job.import_report["warnings"][0]


def test_http_a_failed_asset_does_not_abort_the_import(course):
    job = _drive(_queue(course["id"]))
    assert job.status == "imported"
    kinds = {u["kind"] for u in job.import_report["unsupported"]}
    assert "missing_media" in kinds                      # ast_gone... returned 404
    assert client.post(f"{ADMIN}/courses/{course['id']}/publish",
                       json={"acknowledged_ai_review": True}).status_code == 422


def test_http_a_job_that_finished_before_is_not_imported_twice(course):
    def module_count() -> int:
        with SessionLocal() as db:
            return len(db.scalars(select(CourseModule).where(
                CourseModule.course_id == course["id"])).all())

    first = _drive(_queue(course["id"]))
    assert first.status == "imported"
    after_first = module_count()
    assert after_first > 0
    second = _drive(_queue(course["id"], "A different brief for the same classroom."))
    assert second.status == "imported"
    assert second.import_report["already_imported"] is True
    assert module_count() == after_first          # nothing duplicated


def test_http_duplicate_and_confidential_guards_still_hold(course):
    payload = {"instructions": "Exactly the same instructions for the duplicate check.",
               "material_ids": []}
    first = client.post(f"{ADMIN}/courses/{course['id']}/generate", json=payload)
    assert first.status_code == 202
    assert client.post(f"{ADMIN}/courses/{course['id']}/generate", json=payload).status_code == 409
    secret = client.post(f"{ADMIN}/courses/{course['id']}/materials",
                         files={"file": ("schedule.pdf", b"%PDF-1.4 x", "application/pdf")},
                         data={"sensitivity": "confidential"}).json()
    blocked = client.post(f"{ADMIN}/courses/{course['id']}/generate", json={
        "instructions": "Summarise the attached client schedule into a course.",
        "material_ids": [secret["id"]]})
    assert blocked.status_code == 422 and "confidential" in str(blocked.json())
    assert not STATE.get("materials")                  # nothing reached OpenMAIC


def test_http_asset_and_document_ids_are_validated_before_any_request():
    client_ = openmaic.OpenMAICClient(base_url="http://127.0.0.1:1")
    for bad in ("../../etc/passwd", "ast_", "gen_img_1", "http://evil/x", ""):
        with pytest.raises(openmaic.OpenMAICError):
            client_.fetch_asset(bad)
    with pytest.raises(openmaic.OpenMAICError):
        client_.fetch_classroom_document("../../admin")


def test_retrying_a_job_whose_classroom_exists_reimports_instead_of_regenerating(course):
    """Regression: Retry re-queued the job from scratch, which would pay for a second
    generation even though OpenMAIC had already produced the classroom."""
    job_id = _queue(course["id"])
    with SessionLocal() as db:
        job = db.get(GenerationJob, job_id)
        job.status, job.openmaic_classroom_id = "failed", "stage-abc123"
        db.commit()
    retried = client.post(f"{ADMIN}/generation-jobs/{job_id}/retry").json()
    assert (retried["status"], retried["step"]) == ("generated", "import_retry")
    job = _drive(job_id)
    assert job.status == "imported", job.last_error
    assert not [s for s in STATE.get("seen", []) if s["path"] == "/api/generate-classroom"]


def test_word_and_powerpoint_are_sent_to_openmaic_as_markdown(course):
    """This OpenMAIC build extracts PDF/TXT/Markdown only (found live: the generator failed
    with 'materials have a type this server cannot extract'). Minet converts Office files."""
    import io
    from docx import Document
    from pptx import Presentation

    buf = io.BytesIO(); d = Document(); d.add_heading("Principles", 1)
    d.add_paragraph("Utmost good faith applies to every policy."); d.save(buf)
    deck_buf = io.BytesIO(); deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[1])
    slide.shapes.title.text = "What is insurance?"
    slide.placeholders[1].text = "Risk transfer for a premium"
    deck.save(deck_buf)
    ids = []
    for name, data, mime in (
            ("principles.docx", buf.getvalue(),
             "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
            ("intro.pptx", deck_buf.getvalue(),
             "application/vnd.openxmlformats-officedocument.presentationml.presentation")):
        r = client.post(f"{ADMIN}/courses/{course['id']}/materials",
                        files={"file": (name, data, mime)}, data={"sensitivity": "internal"})
        assert r.status_code == 201, r.text
        ids.append(r.json()["id"])
    queued = client.post(f"{ADMIN}/courses/{course['id']}/generate",
                         json={"instructions": "Build a course from these.", "material_ids": ids})
    job = _drive(queued.json()["id"])
    assert job.status == "imported", job.last_error
    assert sorted(STATE["materials"]) == ["intro.md", "principles.md"]


def test_an_unconvertible_format_is_refused_at_upload():
    from app.integrations.openmaic import material_extension_supported
    for name in ("sheet.xlsx", "photo.png", "talk.mp3"):
        assert not material_extension_supported(name)
    for name in ("a.pdf", "a.docx", "a.pptx", "a.md", "a.txt", "a.csv"):
        assert material_extension_supported(name)



# --- AI provider choice (Xenova = OpenMAIC's untouched default, Gemini = added) -----

def test_xenova_generation_clears_the_override_so_openmaic_uses_its_own_default(course):
    job = _drive(_queue(course["id"]))                      # no provider given -> default
    assert job.status == "imported", job.last_error
    assert job.ai_provider == "xenova"
    assert STATE["llm_changes"] == [{"kind": "slots", "clear": ["llm"]}]
    paths = [r["path"] for r in STATE["seen"]]
    assert paths.index("/api/model-config") < paths.index("/api/generate-classroom")


def test_gemini_generation_sets_openmaics_llm_slot_before_the_run(course, monkeypatch):
    monkeypatch.setitem(config.OPENMAIC_PROVIDERS["gemini"], "enabled", True)
    queued = client.post(f"{ADMIN}/courses/{course['id']}/generate", json={
        "instructions": "Build a short claims triage course.", "material_ids": [],
        "ai_provider": "gemini"})
    assert queued.status_code == 202 and queued.json()["ai_provider"] == "gemini"
    job = _drive(queued.json()["id"])
    assert job.status == "imported", job.last_error
    assert STATE["llm_changes"] == [{"kind": "slots", "set": {"llm": {
        "model": "gemini:gemini-3.8-flash", "fallback": "gemini:gemini-3.6-flash"}}}]


def test_a_disabled_or_unknown_provider_is_refused(course, monkeypatch):
    monkeypatch.setitem(config.OPENMAIC_PROVIDERS["gemini"], "enabled", False)
    for provider, text in (("gemini", "not enabled"), ("chatgpt", "Unknown")):
        r = client.post(f"{ADMIN}/courses/{course['id']}/generate", json={
            "instructions": "Build a short claims triage course.", "material_ids": [],
            "ai_provider": provider})
        assert r.status_code == 422 and text in str(r.json())


def test_a_settings_conflict_is_retried_once(course):
    STATE["model_config_revision"] = 7                     # stale revision on first PUT is fine:
    job = _drive(_queue(course["id"]))                     # GET returns the current one
    assert job.status == "imported", job.last_error


def test_the_worker_never_switches_provider_while_another_run_is_generating(course, monkeypatch):
    """OpenMAIC reads the llm slot at every step: a Gemini run must wait for a Xenova run."""
    from app.jobs import worker
    monkeypatch.setitem(config.OPENMAIC_PROVIDERS["gemini"], "enabled", True)
    monkeypatch.setattr(config, "OPENMAIC_MAX_ACTIVE_RUNS", 50)
    running = _queue(course["id"], "A Xenova course that is still generating.")
    with SessionLocal() as db:
        job = db.get(GenerationJob, running)
        job.status, job.openmaic_job_id = "processing", "run-still-going"
        db.commit()
    gem = client.post(f"{ADMIN}/courses/{course['id']}/generate", json={
        "instructions": "A Gemini course queued behind it.", "material_ids": [],
        "ai_provider": "gemini"}).json()["id"]
    with SessionLocal() as db:
        assert worker.claim_job(db, only_job_ids=[gem]) is None
        assert "Xenova AI" in db.get(GenerationJob, gem).message


def test_the_administrator_reviews_the_slides_and_the_lessons_are_built_from_them(course, monkeypatch):
    from app.media import deck as slide_deck
    monkeypatch.setenv("AI_OUTPUT_REVIEW", "true")

    def model_slides(paragraphs, wanted, *, title, on_screen):
        return {i: {"heading": f"Model heading {i + 1}", "points": ["From the model"]} for i in wanted}

    monkeypatch.setattr(slide_deck.llm, "configured", lambda: True)
    monkeypatch.setattr(slide_deck, "draft", model_slides)
    job_id = _queue(course["id"])
    assert _drive(job_id, steps=14).step == "awaiting_approval"
    out = client.get(f"{ADMIN}/generation-jobs/{job_id}/output").json()
    scenes = out["scenes"]
    assert len(scenes) >= 3 and out["course_title"]
    first = scenes[0]["slides"]
    assert first and first[0]["heading"] == "Model heading 1" and first[0]["narration"]
    everything = list(range(1, len(scenes) + 1))
    for bad in ([{"title": "A", "topics": [1]}],                                   # leaves topics out
                [{"title": "A", "topics": everything[1:]}, {"title": "B", "topics": [1]}],   # out of order
                [{"title": " ", "topics": everything}]):                            # no title
        r = client.post(f"{ADMIN}/generation-jobs/{job_id}/approve", json={"lessons": bad})
        assert r.status_code == 422, r.text
    edited = [{**first[0], "heading": "My own heading", "points": ["Point one", "Point two"]},
              {**first[1], "narration": "Said the way the team wants it."} if len(first) > 1 else first[0],
              {"narration": "A whole new passage the admin wrote.", "heading": "Added slide",
               "points": ["Extra fact"], "table": None, "picture": None}]
    plan = {"lessons": [{"title": "First two topics together", "topics": everything[:2],
                         "topic_slides": {"1": edited, "2": scenes[1]["slides"]}},
                        {"title": "The rest", "topics": everything[2:]}]}
    bogus = {"lessons": [{**plan["lessons"][0], "topic_slides": {"1": [{**edited[0], "picture": 987654}]}},
                         plan["lessons"][1]]}
    assert client.post(f"{ADMIN}/generation-jobs/{job_id}/approve", json=bogus).status_code == 422
    assert client.post(f"{ADMIN}/generation-jobs/{job_id}/approve", json=plan).status_code == 200
    job = _drive(job_id, steps=3)
    assert job.status == "imported", job.last_error
    with SessionLocal() as db:
        lessons = db.scalars(select(Lesson).join(CourseModule, CourseModule.id == Lesson.module_id)
                             .where(CourseModule.course_id == course["id"])
                             .order_by(CourseModule.position)).all()
        assert [l.title for l in lessons] == ["First two topics together", "The rest"]
        blocks = db.scalars(select(ContentBlock).where(ContentBlock.lesson_id == lessons[0].id)
                            .order_by(ContentBlock.position)).all()
        script = [b for b in blocks if b.block_type == "notes" and b.title == "Narration"]
        assert len(script) == 1                                # one script for the whole lesson
        assert not [b for b in blocks if b.block_type == "audio"]      # recorded later, in our voice
        assert script[0].data["spoken"] == []
        said = script[0].data["text"].split("\n\n")
        assert said[0] == edited[0]["narration"] and "A whole new passage the admin wrote." in said
        kept = script[0].data["deck"]["slides"]
        assert kept[0]["heading"] == "My own heading" and kept[0]["points"] == ["Point one", "Point two"]
        assert all(entry["by"] == "admin" for entry in kept)   # the video shows what was approved
        assert [e["for"] for e in kept][:len(said)] == said[:len(kept)]
        assert not [b for b in blocks if "team" in (b.title or "").lower()]
        assert lessons[0].estimated_minutes >= 1


def test_a_photo_attached_while_reviewing_ends_up_on_its_slide(course, monkeypatch):
    import io
    from PIL import Image
    monkeypatch.setenv("AI_OUTPUT_REVIEW", "true")
    job_id = _queue(course["id"])
    assert _drive(job_id, steps=14).step == "awaiting_approval"
    buf = io.BytesIO()
    Image.new("RGB", (600, 400), (20, 20, 200)).save(buf, "JPEG")
    r = client.post(f"{ADMIN}/generation-jobs/{job_id}/slide-photos",
                    files={"file": ("team.jpg", buf.getvalue(), "image/jpeg")})
    assert r.status_code == 201, r.text
    photo = r.json()["asset_id"]
    bad = client.post(f"{ADMIN}/generation-jobs/{job_id}/slide-photos",
                      files={"file": ("x.jpg", b"not an image", "image/jpeg")})
    assert bad.status_code == 422
    scenes = client.get(f"{ADMIN}/generation-jobs/{job_id}/output").json()["scenes"]
    slides = [{**s, "picture": photo if n == 0 else None} for n, s in enumerate(scenes[0]["slides"])]
    plan = {"lessons": [{"title": scene["title"], "topics": [scene["number"]],
                         "topic_slides": {"1": slides} if scene["number"] == 1 else {}}
                        for scene in scenes]}
    assert client.post(f"{ADMIN}/generation-jobs/{job_id}/approve", json=plan).status_code == 200
    assert _drive(job_id, steps=3).status == "imported"
    with SessionLocal() as db:
        lesson = db.scalars(select(Lesson).join(CourseModule, CourseModule.id == Lesson.module_id)
                            .where(CourseModule.course_id == course["id"])
                            .order_by(CourseModule.position)).first()
        blocks = db.scalars(select(ContentBlock).where(ContentBlock.lesson_id == lesson.id)).all()
        image = [b for b in blocks if b.block_type == "image"]
        # the topic's own picture stays; the attached photo joins it, once
        assert [b.data["asset_id"] for b in image].count(photo) == 1
        assert [b for b in image if b.data.get("slide_photo")][0].data["asset_id"] == photo
        script = next(b for b in blocks if b.block_type == "notes" and b.title == "Narration")
        assert script.data["deck"]["slides"][0]["picture"] == photo


def test_the_administrator_reads_the_ai_output_before_lessons_are_made(course, monkeypatch):
    from app.jobs import worker
    monkeypatch.setenv("AI_OUTPUT_REVIEW", "true")
    job_id = _queue(course["id"])
    job = _drive(job_id, steps=14)
    assert (job.status, job.step) == ("generated", "awaiting_approval"), (job.status, job.step)
    with SessionLocal() as db:
        assert db.query(Lesson).join(CourseModule, CourseModule.id == Lesson.module_id).filter(
            CourseModule.course_id == course["id"]).count() == 0
        assert worker.claim_job(db, only_job_ids=[job_id]) is None      # nothing runs it by itself
    out = client.get(f"{ADMIN}/generation-jobs/{job_id}/output")
    assert out.status_code == 200, out.text
    body = out.json()
    assert body["scenes"] and all(s["title"] for s in body["scenes"])
    assert any(part["text"] for s in body["scenes"] for part in s["parts"])
    assert client.post(f"{ADMIN}/generation-jobs/{job_id}/approve").status_code == 200
    assert client.post(f"{ADMIN}/generation-jobs/{job_id}/approve").status_code == 409
    job = _drive(job_id, steps=3)
    assert job.status == "imported", job.last_error
    with SessionLocal() as db:
        assert db.query(Lesson).join(CourseModule, CourseModule.id == Lesson.module_id).filter(
            CourseModule.course_id == course["id"]).count() == len(body["scenes"])


def test_discarding_the_ai_output_makes_no_lessons(course, monkeypatch):
    monkeypatch.setenv("AI_OUTPUT_REVIEW", "true")
    job_id = _queue(course["id"])
    assert _drive(job_id, steps=14).step == "awaiting_approval"
    assert client.post(f"{ADMIN}/generation-jobs/{job_id}/cancel").json()["status"] == "cancelled"
    with SessionLocal() as db:
        assert db.query(Lesson).join(CourseModule, CourseModule.id == Lesson.module_id).filter(
            CourseModule.course_id == course["id"]).count() == 0


def test_an_imported_ai_course_queues_a_narrated_video_for_every_lesson(course):
    from app.lms_models import Lesson, MediaJob
    job = _drive(_queue(course["id"]))
    assert job.status == "imported", job.last_error
    with SessionLocal() as db:
        lessons = db.scalars(select(Lesson.id).join(CourseModule, CourseModule.id == Lesson.module_id)
                             .where(CourseModule.course_id == course["id"])).all()
        jobs = db.scalars(select(MediaJob).where(
            MediaJob.course_id == course["id"],
            MediaJob.kind.in_(("assemble_video", "renarrate")))).all()
        assert lessons and sorted(j.lesson_id for j in jobs) == sorted(lessons)
        # generated audio is recorded in the course voice first, then the video is made
        assert all(j.params["then_video"] for j in jobs if j.kind == "renarrate")


# --- a paused run is resumed, not thrown away ----------------------------------------

def _starts() -> int:
    return len([s for s in STATE.get("seen", []) if s["path"] == "/api/generate-classroom"])


def test_a_paused_run_is_resumed_not_started_again(course):
    """Regression (live Gemini run): a step timeout paused the run with 2 of 3 scenes done,
    and Minet's retry started a brand-new generation, throwing that work away."""
    STATE["pause_once"] = True
    job = _drive(_queue(course["id"]), steps=8)
    assert job.status == "imported", job.last_error
    assert _starts() == 1 and len(STATE["retries"]) == 1
    assert STATE["retries"][0] == job.openmaic_job_id


def test_a_run_that_cannot_be_resumed_starts_a_new_one(course):
    STATE["pause_once"], STATE["retry_refused"] = True, True
    job_id = _queue(course["id"])
    _drive(job_id, steps=3)                          # start, pause, refused resume -> new run
    assert STATE["retries"] and _starts() == 2
