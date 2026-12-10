"""Lesson videos: FFmpeg assembly (real FFmpeg), fal.ai clips (mocked client, never a paid
call), uploaded videos, cost controls and permissions."""
from __future__ import annotations

import io
import subprocess
from datetime import datetime
from pathlib import Path

import pytest
from PIL import Image
from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.integrations import fal_video
from app.lms_models import ContentBlock, Course, CourseModule, Lesson, MediaAsset, MediaJob
from app.main import app
from app.media import jobs as media
from app.media import deck, design, narration, probe
from app.storage import get_storage
from tests.test_lms import _delete_course

from helpers import admin_client  # noqa: E402

client = admin_client()   # Super admin: these tests exercise the authoring tools
ADMIN = "/api/lms/admin"
needs_ffmpeg = pytest.mark.skipif(not probe.available(), reason="ffmpeg not installed")


from app.media import assemble


def _tone(seconds: float) -> bytes:
    return subprocess.run([probe.FFMPEG, "-v", "error", "-f", "lavfi", "-i",
                           f"sine=frequency=440:duration={seconds}", "-ar", "24000", "-ac", "1",
                           "-f", "wav", "pipe:1"], capture_output=True, check=True).stdout


@pytest.fixture
def lesson():
    """A published-style lesson with a slide, a two-paragraph script and two audio clips."""
    r = client.post(f"{ADMIN}/courses", json={"title": "Video test course", "summary": "x",
                                              "objectives": ["y"]})
    course_id = r.json()["id"]
    with SessionLocal() as db:
        module = CourseModule(course_id=course_id, title="Module", position=0)
        db.add(module); db.flush()
        les = Lesson(module_id=module.id, title="Risk Pooling", position=0, estimated_minutes=5)
        db.add(les); db.flush()
        db.add(ContentBlock(lesson_id=les.id, block_type="rich_text", position=0, data={
            "html": "<p>Risk Pooling</p><p>Many pay a little</p><p>The few are paid</p>",
            "text": "Risk Pooling\nMany pay a little\nThe few are paid"}))
        db.add(ContentBlock(lesson_id=les.id, block_type="notes", position=1, data={
            "html": "<p>First, premiums from many people form a pool.</p>"
                    "<p>Then the pool pays the few who suffer a loss.</p>"}))
        storage = get_storage()
        for i in range(2):
            stored = storage.save_bytes(f"courses/{course_id}/media", f"n{i}.wav", _tone(1.5))
            asset = MediaAsset(original_filename=f"n{i}.wav", stored_filename=stored.stored_filename,
                               storage_key=stored.storage_key, mime_type="audio/wav",
                               size_bytes=stored.size_bytes, checksum=stored.checksum,
                               kind="audio", visibility="course", course_id=course_id)
            db.add(asset); db.flush()
            db.add(ContentBlock(lesson_id=les.id, block_type="audio", position=2 + i,
                                data={"asset_id": asset.id, "src": f"/api/lms/assets/{asset.id}",
                                      "narration": True, "voice": "bm_george"}))
        db.commit()
        lesson_id = les.id
    yield lesson_id
    _delete_course(course_id)
    get_storage().delete_prefix(f"courses/{course_id}")


def _run_worker(times: int = 5) -> None:
    for _ in range(times):
        with SessionLocal() as db:
            for j in db.query(MediaJob).filter(MediaJob.status.in_(("queued", "processing"))):
                j.next_poll_at = None
            db.commit()
            if not media.tick(db):
                break


# ----------------------------------------------------------------------- FFmpeg -----

@needs_ffmpeg
def test_assembled_video_has_narration_captions_and_sits_on_top_of_the_lesson(lesson):
    r = client.post(f"{ADMIN}/lessons/{lesson}/video/assemble")
    assert r.status_code == 202 and r.json()["provider"] == "ffmpeg"
    _run_worker()
    with SessionLocal() as db:
        job = db.query(MediaJob).filter_by(lesson_id=lesson).one()
        assert job.status == "completed", job.last_error
        video = db.get(MediaAsset, job.output_asset_id)
        info = probe.probe(get_storage().path(video.storage_key))
        assert info.video_codec == "h264" and info.audio_codec == "aac"
        assert (info.width, info.height) == (1920, 1080)
        assert 3 + 3 + 4 - 0.5 <= info.duration <= 3 + 3 + 4 + 0.5     # intro + 2x1.5s + outro
        vtt = get_storage().read_bytes(db.get(MediaAsset, job.caption_asset_id).storage_key).decode()
        assert vtt.startswith("WEBVTT") and "premiums from many people" in vtt
        assert "00:00:03.000 -->" in vtt                               # first cue after the intro
        row = db.get(Lesson, lesson)                    # a ~10s video, not minutes per clip
        assert row.estimated_minutes == 1
        assert db.get(CourseModule, row.module_id).estimated_minutes == 1
        assert db.get(Course, _course_id(lesson)).estimated_minutes == 1
        top = db.query(ContentBlock).filter_by(lesson_id=lesson).order_by(ContentBlock.position).first()
        assert top.block_type == "video" and top.data["captions_src"].endswith(str(job.caption_asset_id))
        assert db.query(ContentBlock).filter_by(lesson_id=lesson, block_type="notes").count() == 1


@needs_ffmpeg
def test_reassembling_replaces_the_previous_assembled_video(lesson):
    for _ in range(2):
        client.post(f"{ADMIN}/lessons/{lesson}/video/assemble")
        _run_worker()
    with SessionLocal() as db:
        assert db.query(ContentBlock).filter_by(lesson_id=lesson, block_type="video").count() == 1


# ------------------------------------------------------------------------ fal.ai ----

class FakeFal:
    calls: list = []
    status_answers: list = []

    def __init__(self, *a, **k):
        pass

    def submit(self, model, payload):
        FakeFal.calls.append(("submit", model, payload))
        return fal_video.Submitted("req-1", "https://queue.fal.run/x/requests/req-1/status",
                                   "https://queue.fal.run/x/requests/req-1", None)

    def status(self, url):
        FakeFal.calls.append(("status",))
        answer = FakeFal.status_answers.pop(0) if FakeFal.status_answers else {"status": "COMPLETED"}
        if isinstance(answer, Exception):
            raise answer
        return answer

    def result(self, url):
        return {"video": {"url": "https://v3.fal.media/files/clip.mp4"}, "duration": 2}

    def download(self, url, max_bytes=0):
        return subprocess.run([probe.FFMPEG, "-v", "error", "-f", "lavfi", "-i",
                               "testsrc=size=320x240:rate=25:duration=2", "-pix_fmt", "yuv420p",
                               "-c:v", "libx264", "-f", "mp4", "-movflags", "frag_keyframe+empty_moov",
                               "pipe:1"], capture_output=True, check=True).stdout


@pytest.fixture
def fal(monkeypatch):
    monkeypatch.setenv("FAL_VIDEO_ENABLED", "true")
    monkeypatch.setenv("FAL_DAILY_SPEND_LIMIT_USD", "1.00")
    monkeypatch.setattr(fal_video, "FalClient", FakeFal)
    FakeFal.calls, FakeFal.status_answers = [], []
    return FakeFal


def _request(lesson, **extra):
    body = {"prompt": "A calm office scene illustrating insurance risk pooling.",
            "duration": 5, "resolution": "480p", **extra}
    return client.post(f"{ADMIN}/lessons/{lesson}/video/fal", json=body)


def test_a_zero_daily_limit_blocks_paid_generation(lesson, monkeypatch, fal):
    monkeypatch.setenv("FAL_DAILY_SPEND_LIMIT_USD", "0")
    r = _request(lesson)
    assert r.status_code == 422 and "budget" in str(r.json())
    assert fal.calls == []


def test_fal_is_off_until_enabled(lesson, monkeypatch, fal):
    monkeypatch.setenv("FAL_VIDEO_ENABLED", "false")
    assert _request(lesson).status_code == 422


@needs_ffmpeg
def test_fal_clip_waits_for_approval_then_is_stored_in_minet(lesson, fal):
    job = _request(lesson).json()
    assert job["status"] == "pending_approval" and job["estimated_cost_usd"] == 0.25
    _run_worker()
    assert fal.calls == []                                   # nothing sent before approval
    assert client.post(f"{ADMIN}/media-jobs/{job['id']}/approve").json()["status"] == "queued"
    _run_worker()
    assert [c[0] for c in fal.calls].count("submit") == 1
    assert fal.calls[0][2]["prompt"].startswith("A calm office") and fal.calls[0][2]["duration"] == 5
    with SessionLocal() as db:
        done = db.get(MediaJob, job["id"])
        assert done.status == "completed", done.last_error
        stored = db.get(MediaAsset, done.output_asset_id)
        assert get_storage().exists(stored.storage_key)        # copied, not a fal URL
        block = db.query(ContentBlock).filter_by(lesson_id=lesson, block_type="video").one()
        assert block.data["src"] == f"/api/lms/assets/{stored.id}"


def test_a_polling_failure_never_resubmits_the_request(lesson, fal):
    fal.status_answers = [fal_video.FalError("network blip", retryable=True),
                          {"status": "IN_PROGRESS"}]
    job = _request(lesson).json()
    client.post(f"{ADMIN}/media-jobs/{job['id']}/approve")
    _run_worker(times=3)
    assert [c[0] for c in fal.calls].count("submit") == 1
    # even a manual retry after failure only re-polls the same request
    with SessionLocal() as db:
        j = db.get(MediaJob, job["id"]); j.status = "failed"; db.commit()
    client.post(f"{ADMIN}/media-jobs/{job['id']}/retry")
    _run_worker(times=2)
    assert [c[0] for c in fal.calls].count("submit") == 1


def test_per_course_limit_and_duplicate_requests(lesson, monkeypatch, fal):
    monkeypatch.setenv("FAL_MAX_VIDEO_GENERATIONS_PER_COURSE", "1")
    monkeypatch.setenv("FAL_DAILY_SPEND_LIMIT_USD", "5")
    first = _request(lesson).json()
    assert _request(lesson).json()["id"] == first["id"]       # same request -> same job
    client.post(f"{ADMIN}/media-jobs/{first['id']}/approve")
    r = _request(lesson, prompt="A different prompt about pooling premiums in an office.")
    assert r.status_code == 422 and "limit 1" in str(r.json())


def test_reject_and_cancel_send_nothing(lesson, fal):
    a = _request(lesson).json()
    assert client.post(f"{ADMIN}/media-jobs/{a['id']}/reject").json()["status"] == "rejected"
    b = _request(lesson, prompt="Another calm office scene about insurance claims.").json()
    assert client.post(f"{ADMIN}/media-jobs/{b['id']}/cancel").json()["status"] == "cancelled"
    _run_worker()
    assert fal.calls == []


def test_only_super_admins_can_approve_spend(lesson, monkeypatch, fal):
    """Billable generation is approved by a Super admin. An Innovation admin can request it, not approve it."""
    from helpers import PETER, login
    job = _request(lesson).json()
    peter = login(*PETER)
    assert peter.post(f"{ADMIN}/media-jobs/{job['id']}/approve").status_code == 403
    assert peter.post(f"{ADMIN}/media-jobs/{job['id']}/reject").status_code == 403
    assert client.post(f"{ADMIN}/media-jobs/{job['id']}/reject").status_code == 200   # Super admin


# ------------------------------------------------------------------------ upload ----

@needs_ffmpeg
def test_uploaded_video_is_validated_and_attached(lesson):
    good = FakeFal().download("")
    r = client.post(f"{ADMIN}/lessons/{lesson}/video/upload",
                    files={"file": ("sandbox-clip.mp4", good, "video/mp4")})
    assert r.status_code == 201 and r.json()["status"] == "completed"
    bad = client.post(f"{ADMIN}/lessons/{lesson}/video/upload",
                      files={"file": ("fake.mp4", b"not a video at all", "video/mp4")})
    assert bad.status_code == 422
    wrong = client.post(f"{ADMIN}/lessons/{lesson}/video/upload",
                        files={"file": ("notes.txt", b"hello", "text/plain")})
    assert wrong.status_code == 422


def test_media_settings_report_costs_and_state(lesson):
    s = client.get(f"{ADMIN}/media/settings").json()
    assert s["fal"]["prices"]["480p"] == 0.05 and s["fal"]["sandbox_url"].startswith("https://fal.ai/")
    assert "api_key" not in str(s).lower()


# --------------------------------------------------------------- editing the voice ----

from app.media import narration

OLD = ["First, premiums from many people form a pool.",
       "Then the pool pays the few who suffer a loss."]


@pytest.fixture
def voice(monkeypatch):
    said: list[str] = []

    def fake(text, voice):
        said.append(text)
        return _tone(2.5)

    monkeypatch.setattr(narration, "voice_available", lambda: True)
    monkeypatch.setattr(narration, "synthesize", fake)
    return said


def _rebuild(lesson_id):
    r = client.post(f"{ADMIN}/lessons/{lesson_id}/video/assemble")
    assert r.status_code == 202, r.text
    return r.json()


def _outdated(lesson_id):
    return client.get(f"{ADMIN}/lessons/{lesson_id}").json()["video_outdated"]


def _course_id(lesson_id):
    with SessionLocal() as db:
        return db.get(CourseModule, db.get(Lesson, lesson_id).module_id).course_id


def _clips(db, lesson_id):
    return [b for b in narration.lesson_blocks(db, lesson_id) if narration.is_clip(b)]


@needs_ffmpeg
def test_editing_the_script_rerecords_only_what_changed_and_rebuilds_the_video(lesson, voice):
    client.post(f"{ADMIN}/lessons/{lesson}/video/assemble")
    _run_worker()
    with SessionLocal() as db:
        before = [b.data["asset_id"] for b in _clips(db, lesson)]
    new = "Then the pool pays the people who actually suffer a loss."
    assert _outdated(lesson) == []
    r = client.put(f"{ADMIN}/lessons/{lesson}/narration", json={"text": f"{OLD[0]}\n\n{new}"})
    assert r.status_code == 200 and r.json()["video_updating"] is True
    _run_worker()                                            # nobody pressed anything
    assert _outdated(lesson) == []
    assert voice == [new]                                    # the unchanged paragraph is reused
    with SessionLocal() as db:
        clips = _clips(db, lesson)
        assert len(clips) == 2 and clips[0].data["asset_id"] == before[0]
        assert clips[1].data["asset_id"] != before[1]
        blocks = narration.lesson_blocks(db, lesson)
        assert [b.block_type for b in blocks] == ["video", "rich_text", "notes", "audio", "audio"]
        assert narration.paragraphs_of(narration.script_block(blocks)) == [OLD[0], new]
        jobs = db.query(MediaJob).filter_by(lesson_id=lesson, kind="assemble_video").all()
        assert len(jobs) == 2 and all(j.status == "completed" for j in jobs)
        latest = max(jobs, key=lambda j: j.id)
        vtt = get_storage().read_bytes(db.get(MediaAsset, latest.caption_asset_id).storage_key).decode()
        assert "actually suffer" in vtt                      # captions match the new voice


def test_adding_a_paragraph_records_one_more_clip(lesson, voice):
    extra = "Finally, remember the premium is the price of the cover."
    client.put(f"{ADMIN}/lessons/{lesson}/narration", json={"text": "\n\n".join(OLD + [extra])})
    _run_worker()
    assert voice == [extra]
    with SessionLocal() as db:
        assert len(_clips(db, lesson)) == 3


def test_a_voice_failure_keeps_the_old_audio_and_can_be_retried(lesson, voice, monkeypatch):
    monkeypatch.setattr(media, "MAX_ATTEMPTS", 1)
    with SessionLocal() as db:
        before = [b.data["asset_id"] for b in _clips(db, lesson)]

    def broken(text, chosen):
        raise narration.NarrationError("voice crashed")

    monkeypatch.setattr(narration, "synthesize", broken)
    client.put(f"{ADMIN}/lessons/{lesson}/narration", json={"text": "A completely new script."})
    with SessionLocal() as db:
        job = {"id": db.query(MediaJob).filter_by(lesson_id=lesson, kind="renarrate").one().id}
    _run_worker()
    with SessionLocal() as db:
        assert db.get(MediaJob, job["id"]).status == "failed"
        assert [b.data["asset_id"] for b in _clips(db, lesson)] == before
    monkeypatch.setattr(narration, "synthesize", lambda text, voice: _tone(1.0))
    client.post(f"{ADMIN}/media-jobs/{job['id']}/retry")
    _run_worker()
    with SessionLocal() as db:
        assert db.get(MediaJob, job["id"]).status == "completed"
        assert len(_clips(db, lesson)) == 1


def test_without_the_voice_the_script_saves_but_cannot_be_rebuilt(lesson, monkeypatch):
    monkeypatch.setattr(narration, "voice_available", lambda: False)
    assert client.put(f"{ADMIN}/lessons/{lesson}/narration",
                      json={"text": "New words."}).status_code == 200
    r = client.post(f"{ADMIN}/lessons/{lesson}/video/assemble")
    assert r.status_code == 422 and "not running" in str(r.json())


def test_an_empty_script_is_refused(lesson, voice):
    assert client.put(f"{ADMIN}/lessons/{lesson}/narration", json={"text": "  \n\n "}).status_code == 422


def test_captions_come_from_the_script_not_from_an_earlier_note(lesson):
    """Regression: knowledge-check lessons start with a different note."""
    with SessionLocal() as db:
        for b in narration.lesson_blocks(db, lesson):
            b.position += 1
        script = next(b for b in narration.lesson_blocks(db, lesson) if b.block_type == "notes")
        script.title = "Narration"
        db.add(ContentBlock(lesson_id=lesson, block_type="notes", title="Knowledge check",
                            position=0, data={"html": "<p>Questions are in the assessment.</p>"}))
        db.commit()
        blocks = narration.lesson_blocks(db, lesson)
        assert narration.paragraphs_of(narration.script_block(blocks)) == OLD


@needs_ffmpeg
def test_edits_to_title_and_slides_update_the_video_by_themselves(lesson):
    _rebuild(lesson)
    _run_worker()
    with SessionLocal() as db:
        module = db.get(CourseModule, db.get(Lesson, lesson).module_id)
        module.title = "Risk Pooling"
        db.commit()
        module_id = module.id
        slide_id = db.query(ContentBlock).filter_by(lesson_id=lesson, block_type="rich_text").one().id
    assert client.patch(f"{ADMIN}/lessons/{lesson}",
                        json={"title": "How Risk Pooling Works"}).status_code == 200
    assert _outdated(lesson) == ["lesson title"]
    r = client.patch(f"{ADMIN}/blocks/{slide_id}", json={
        "block_type": "rich_text", "title": None,
        "data": {"html": "<p>Risk Pooling</p><p>A new point</p>", "text": "Risk Pooling A new point"}})
    assert r.status_code == 200, r.text
    with SessionLocal() as db:
        assert db.get(CourseModule, module_id).title == "How Risk Pooling Works"
        waiting = db.query(MediaJob).filter_by(lesson_id=lesson, kind="assemble_video",
                                               status="queued").all()
        assert len(waiting) == 1                         # two quick edits, one rebuild
        assert waiting[0].next_poll_at is not None       # after a short pause
    detail = client.get(f"{ADMIN}/lessons/{lesson}").json()
    assert detail["video_updating"] is True
    course = client.get(f"{ADMIN}/courses/{_course_id(lesson)}").json()
    assert course["modules"][0]["lessons"][0]["video_updating"] is True
    _run_worker()
    detail = client.get(f"{ADMIN}/lessons/{lesson}").json()
    assert detail["video_updating"] is False and detail["video_outdated"] == []
    with SessionLocal() as db:
        data = db.query(ContentBlock).filter_by(lesson_id=lesson, block_type="video").one().data
        titles = [c["title"] for c in data["chapters"]]
        assert titles[0] == "Intro" and titles[-1] == "Summary" and data["duration"] > 8
        starts = [c["start"] for c in data["chapters"]]
        assert starts == sorted(starts) and starts[1] == 3.0


@needs_ffmpeg
def test_a_video_removed_on_purpose_is_not_brought_back_by_an_edit(lesson):
    _rebuild(lesson)
    _run_worker()
    with SessionLocal() as db:
        video_id = db.query(ContentBlock).filter_by(lesson_id=lesson, block_type="video").one().id
    assert client.delete(f"{ADMIN}/blocks/{video_id}").status_code == 204
    client.patch(f"{ADMIN}/lessons/{lesson}", json={"title": "Renamed"})
    with SessionLocal() as db:
        assert db.query(MediaJob).filter(MediaJob.lesson_id == lesson,
                                         MediaJob.status == "queued").count() == 0


@needs_ffmpeg
def test_an_edit_made_while_the_voice_is_recording_is_not_lost(lesson, voice, monkeypatch):
    _rebuild(lesson)
    _run_worker()
    record = narration.synthesize
    later = "The newer words, saved while the voice was still recording."

    def record_and_edit(text, chosen):
        if "older words" in text:
            assert client.put(f"{ADMIN}/lessons/{lesson}/narration",
                              json={"text": later}).status_code == 200
        return record(text, chosen)

    monkeypatch.setattr(narration, "synthesize", record_and_edit)
    client.put(f"{ADMIN}/lessons/{lesson}/narration", json={"text": "The older words."})
    _run_worker(8)
    with SessionLocal() as db:
        script = narration.script_block(narration.lesson_blocks(db, lesson))
        assert narration.paragraphs_of(script) == [later]
        assert script.data["spoken"] == [later]
    detail = client.get(f"{ADMIN}/lessons/{lesson}").json()
    assert detail["video_updating"] is False and detail["video_outdated"] == []


def test_lesson_length_counts_narration_once_however_many_clips_it_has():
    from app.lms_services import lesson_minutes

    def block(kind, **data):
        return ContentBlock(block_type=kind, title=None, data=data)

    script = " ".join(["word"] * 300)                                     # 2 minutes spoken
    parts = [block("rich_text", text=" ".join(["slide"] * 90)),
             block("notes", text=script, narration_script=True)]
    parts += [block("audio", narration=True) for _ in range(8)]
    assert lesson_minutes(parts) == 2
    assert lesson_minutes(parts + [block("video", duration=114.0)]) == 2   # 1:54
    assert lesson_minutes(parts + [block("video", duration=200.0)]) == 4


@needs_ffmpeg
def test_each_narration_passage_gets_its_own_slide_timed_to_its_audio(lesson):
    _rebuild(lesson)
    _run_worker()
    with SessionLocal() as db:
        video = next(b for b in narration.lesson_blocks(db, lesson) if b.block_type == "video")
        starts = [c["start"] for c in video.data["chapters"]]
        assert len(starts) == 4                              # intro, two passages, summary
        assert starts[1] == 3.0 and abs(starts[2] - 4.5) < 0.2 and abs(starts[3] - 6.0) < 0.3
    got = client.get(f"{ADMIN}/lessons/{lesson}/slides").json()["slides"]
    assert [s["narration"] for s in got] == OLD and all(s["heading"] for s in got)


@needs_ffmpeg
def test_the_model_writes_missing_slides_and_invented_figures_are_dropped(lesson, monkeypatch):
    from app.media import deck
    asked = []

    def fake(system, user, **kwargs):
        if system == deck.SYSTEM:                            # diagrams are asked for separately
            asked.append(user)
        return {"slides": [
            {"index": 1, "heading": "Forming the pool", "points": ["Premiums form a pool", "9999 members"]},
            {"index": 2, "heading": "Paying losses", "points": ["The pool pays the few"]}]}

    monkeypatch.setattr(deck.llm, "configured", lambda: True)
    monkeypatch.setattr(deck.llm, "ask_json", fake)
    _rebuild(lesson)
    _run_worker()
    got = client.get(f"{ADMIN}/lessons/{lesson}/slides").json()["slides"]
    assert [s["heading"] for s in got] == ["Forming the pool", "Paying losses"]
    assert got[0]["points"][0] == "Premiums form a pool" and "9999" not in str(got)
    # what the model left out of the lesson text is added, so nothing is lost
    assert "Many pay a little" in str(got) and "The few are paid" in str(got)
    assert _outdated(lesson) == []
    _rebuild(lesson)                                         # nothing missing: not asked again
    _run_worker()
    assert len(asked) == 1


@needs_ffmpeg
def test_an_administrators_slides_are_kept_and_update_the_video(lesson, voice):
    _rebuild(lesson)
    _run_worker()
    slides = client.get(f"{ADMIN}/lessons/{lesson}/slides").json()["slides"]
    slides[0].update(heading="My own heading", points=["My own point"])
    extra = {"heading": "A third slide", "points": [], "narration": "A brand new third passage here.",
             "picture": None}
    r = client.put(f"{ADMIN}/lessons/{lesson}/slides", json={"slides": slides + [extra]})
    assert r.status_code == 200 and r.json()["video_updating"] is True, r.text
    _run_worker()
    assert voice == [extra["narration"]] and _outdated(lesson) == []
    with SessionLocal() as db:
        video = next(b for b in narration.lesson_blocks(db, lesson) if b.block_type == "video")
        assert [c["title"] for c in video.data["chapters"]][1:4] == [
            "My own heading", slides[1]["heading"], "A third slide"]
        slide_text = db.query(ContentBlock).filter_by(lesson_id=lesson, block_type="rich_text").one().id
    # rewording the narration or the lesson text does not undo the administrator's slide
    client.patch(f"{ADMIN}/blocks/{slide_text}", json={"block_type": "rich_text", "title": None,
                 "data": {"html": "<p>Changed</p>", "text": "Changed"}})
    client.put(f"{ADMIN}/lessons/{lesson}/narration", json={"text": "\n\n".join(
        ["Reworded first passage for the pool."] + [s["narration"] for s in (slides + [extra])[1:]])})
    _run_worker()
    got = client.get(f"{ADMIN}/lessons/{lesson}/slides").json()["slides"]
    assert got[0]["heading"] == "My own heading" and got[0]["points"] == ["My own point"]


def test_the_learner_needs_nothing_but_the_video(lesson):
    table = ("<p><strong>Symptom vs cause</strong></p><p>Symptom fix: buy more labels today</p>"
             "<table><tbody><tr><th>Aspect</th><th>Symptom</th></tr>"
             "<tr><td>Typical fix</td><td>Expedite the order</td></tr></tbody></table>")
    with SessionLocal() as db:
        block = db.query(ContentBlock).filter_by(lesson_id=lesson, block_type="rich_text").one()
        block.data = {"html": table, "text": "x"}
        db.commit()
        text_id = block.id
    _rebuild(lesson)
    _run_worker()
    got = client.get(f"{ADMIN}/lessons/{lesson}/slides").json()["slides"]
    assert [["Aspect", "Symptom"], ["Typical fix", "Expedite the order"]] in [s["table"] for s in got]
    assert "buy more labels today" in str([s["points"] for s in got])
    with SessionLocal() as db:
        video = next(b for b in narration.lesson_blocks(db, lesson) if b.block_type == "video")
        assert text_id in video.data["covers"]
        assert len(video.data["chapters"]) == 4               # one chapter per passage
    # an administrator's removal is respected; text added later still reaches the video
    for slide in got:
        slide.update(table=None, points=["Only this"])
    client.put(f"{ADMIN}/lessons/{lesson}/slides", json={"slides": got})
    assert str(client.get(f"{ADMIN}/lessons/{lesson}/slides").json()).count("labels") == 0
    client.patch(f"{ADMIN}/blocks/{text_id}", json={"block_type": "rich_text", "title": None, "data": {
        "html": table + "<p>Escalate every repeated delay to the warehouse lead.</p>", "text": "x"}})
    after = str(client.get(f"{ADMIN}/lessons/{lesson}/slides").json())
    assert "warehouse lead" in after and "labels" not in after


def test_photos_attached_to_slides_join_the_lesson_only_when_saved(lesson, voice):
    buf = io.BytesIO()
    Image.new("RGB", (600, 400), (200, 20, 20)).save(buf, "JPEG")
    url = f"{ADMIN}/lessons/{lesson}/slides/photos"

    def attach(name):
        r = client.post(url, files={"file": (name, buf.getvalue(), "image/jpeg")})
        assert r.status_code == 201, r.text
        return r.json()["asset_id"]

    def photo_assets():
        with SessionLocal() as db:
            return [b.data["asset_id"] for b in narration.lesson_blocks(db, lesson)
                    if b.data.get("slide_photo")]

    first, second = attach("team.jpg"), attach("office.jpg")
    assert photo_assets() == []                       # cancelling leaves nothing behind
    bad = client.post(url, files={"file": ("a.jpg", b"not an image", "image/jpeg")})
    assert bad.status_code == 422
    _rebuild(lesson)
    _run_worker()
    slides = client.get(f"{ADMIN}/lessons/{lesson}/slides").json()["slides"]
    slides[0]["picture"], slides[1]["picture"] = first, second
    assert client.put(f"{ADMIN}/lessons/{lesson}/slides", json={"slides": slides}).status_code == 200
    assert photo_assets() == [first, second]
    _run_worker()
    got = client.get(f"{ADMIN}/lessons/{lesson}/slides").json()
    assert [s["picture"] for s in got["slides"]] == [first, second]
    assert _outdated(lesson) == []
    with SessionLocal() as db:
        blocks = narration.lesson_blocks(db, lesson)
        video = next(b for b in blocks if b.block_type == "video")
        assert {b.id for b in blocks if b.data.get("slide_photo")} <= set(video.data["covers"])
    # taking a photo off its slide removes it from the lesson
    got["slides"][0]["picture"] = None
    client.put(f"{ADMIN}/lessons/{lesson}/slides", json={"slides": got["slides"]})
    assert photo_assets() == [second]


def test_choosing_another_voice_records_the_whole_lesson_again(lesson, voice):
    course = _course_id(lesson)
    assert client.get(f"{ADMIN}/courses/{course}").json()["narrator_voice"] == "bm_george"
    _rebuild(lesson)
    _run_worker()
    assert voice == [] and _outdated(lesson) == []
    assert client.put(f"{ADMIN}/courses/{course}/voice",
                      json={"voice": "robot"}).status_code == 422
    r = client.put(f"{ADMIN}/courses/{course}/voice", json={"voice": "bf_emma"})
    assert r.json()["lessons_queued"] == 1, r.text
    assert _outdated(lesson) == ["narrator voice"]
    _run_worker()
    assert voice == OLD and _outdated(lesson) == []           # never a mix of voices
    with SessionLocal() as db:
        assert [narration.clip_voice(b) for b in narration.lesson_blocks(db, lesson)
                if narration.is_clip(b)] == ["bf_emma", "bf_emma"]


def test_imported_audio_is_recorded_in_the_course_voice(lesson, voice):
    with SessionLocal() as db:
        for b in narration.lesson_blocks(db, lesson):
            if narration.is_clip(b):
                b.data = {k: v for k, v in b.data.items() if k != "voice"}
        db.commit()
        job = media.request_rebuild(db, db.get(Lesson, lesson), None, wait=True)
        assert job.kind == "renarrate" and job.params["then_video"]
    _run_worker()
    assert len(voice) == 2


def test_a_slide_with_only_a_table_and_a_photo_shows_both():
    slide = {"points": [], "table": [["A", "B"], ["1", "2"]], "picture": 5}
    assert [kind for kind, _, _ in assemble._screens(slide)] == ["points", "table"]


def test_slide_design_and_duplicates_survive_saving_and_old_slides_stay_current(lesson):
    first = client.get(f"{ADMIN}/lessons/{lesson}/slides").json()["slides"]
    assert client.put(f"{ADMIN}/lessons/{lesson}/slides", json={"slides": first}).status_code == 200
    with SessionLocal() as db:
        blocks = narration.lesson_blocks(db, lesson)
        before = deck.fingerprint(blocks, db.get(Lesson, lesson).title)
    assert client.put(f"{ADMIN}/lessons/{lesson}/slides", json={"slides": first}).status_code == 200
    with SessionLocal() as db:                      # saving untouched slides changes nothing
        blocks = narration.lesson_blocks(db, lesson)
        assert deck.fingerprint(blocks, db.get(Lesson, lesson).title) == before
    changed = [*first, dict(first[-1])]             # the last slide duplicated
    changed[0] = {**changed[0], "design": {"layout": "grid", "theme": "dark"},
                  "visual": {"type": "stats", "items": [{"label": "2.3%", "note": "Penetration"}]}}
    changed[-1] = {**changed[-1], "heading": "The copy"}
    r = client.put(f"{ADMIN}/lessons/{lesson}/slides", json={"slides": changed})
    assert r.status_code == 200, r.text
    after = client.get(f"{ADMIN}/lessons/{lesson}/slides").json()["slides"]
    assert after[0]["design"] == {"layout": "grid", "theme": "dark"} and after[0]["visual"]["type"] == "stats"
    assert [s["heading"] for s in after] == [s["heading"] for s in changed]
    assert after[1]["design"] is None
    with SessionLocal() as db:
        blocks = narration.lesson_blocks(db, lesson)
        assert deck.fingerprint(blocks, db.get(Lesson, lesson).title) != before


def test_preview_draws_the_slide_without_saving_it(lesson):
    before = client.get(f"{ADMIN}/lessons/{lesson}/slides").json()
    r = client.post(f"{ADMIN}/slides/preview", json={
        "slide": {"heading": "H", "points": ["a", "b", "c"], "design": {"layout": "compare"}},
        "course_title": "C", "lesson_title": "L"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["screens"]) == 1 and body["screens"][0].startswith("data:image/jpeg;base64,")
    assert "do not fit" in body["note"]
    assert client.get(f"{ADMIN}/lessons/{lesson}/slides").json() == before


def test_video_style_is_saved_checked_and_takes_a_logo(lesson, monkeypatch, tmp_path):
    monkeypatch.setattr(design, "BRAND_DIR", tmp_path)
    style = {"primary": "#101010", "accent": "#0E9F6E", "secondary": "#4C74B9", "font": "manrope",
             "theme": "light", "footer": "Hub"}
    assert client.put(f"{ADMIN}/video-style", json={**style, "accent": "green"}).status_code == 422
    assert client.put(f"{ADMIN}/video-style", json=style).status_code == 200
    assert client.get(f"{ADMIN}/video-style").json()["brand"]["font"] == "manrope"
    assert client.post(f"{ADMIN}/video-style/logo",
                       files={"file": ("x.png", b"not a picture", "image/png")}).status_code == 422
    out = io.BytesIO()
    Image.new("RGB", (300, 100), "red").save(out, "PNG")
    r = client.post(f"{ADMIN}/video-style/logo", files={"file": ("x.png", out.getvalue(), "image/png")})
    assert r.status_code == 201 and r.json()["brand"]["logo"] == "logo.png"
    assert client.delete(f"{ADMIN}/video-style/logo").json()["brand"]["logo"] == ""


def test_a_slide_needs_a_heading_and_narration(lesson):
    for bad in ({"heading": "", "points": [], "narration": "Words."},
                {"heading": "H", "points": [], "narration": "  "},
                {"heading": "H", "points": list("abcdefghijk"), "narration": "Words."}):
        r = client.put(f"{ADMIN}/lessons/{lesson}/slides", json={"slides": [bad]})
        assert r.status_code == 422, r.text


@needs_ffmpeg
def test_an_update_made_while_the_voice_is_off_is_queued_and_finishes_later(lesson, monkeypatch):
    monkeypatch.setattr(narration, "voice_available", lambda: True)
    _rebuild(lesson)
    _run_worker()

    def off(text, chosen):
        raise narration.NarrationError("Cannot reach the narration voice")

    monkeypatch.setattr(narration, "voice_available", lambda: False)
    monkeypatch.setattr(narration, "synthesize", off)
    r = client.put(f"{ADMIN}/lessons/{lesson}/narration", json={"text": "Said while the voice was off."})
    assert r.json()["video_updating"] is True
    _run_worker(1)
    with SessionLocal() as db:
        job = db.query(MediaJob).filter_by(lesson_id=lesson, kind="renarrate").one()
        assert job.status == "queued" and job.params["attempts"] == 1
        assert job.next_poll_at > datetime.now()
        assert media.tick(db) is False                       # waits for its turn
    detail = client.get(f"{ADMIN}/lessons/{lesson}").json()
    assert detail["video_retrying"] is True and detail["video_updating"] is False
    monkeypatch.setattr(narration, "synthesize", lambda text, v: _tone(2.0))   # voice is back
    _run_worker(6)
    detail = client.get(f"{ADMIN}/lessons/{lesson}").json()
    assert detail["video_retrying"] is False and detail["video_outdated"] == []


def test_retries_stop_after_the_limit(lesson, voice, monkeypatch):
    def broken(text, chosen):
        raise narration.NarrationError("always broken")

    monkeypatch.setattr(narration, "synthesize", broken)
    monkeypatch.setattr(media, "MAX_ATTEMPTS", 3)
    client.put(f"{ADMIN}/lessons/{lesson}/narration", json={"text": "Never recorded."})
    _run_worker(6)
    with SessionLocal() as db:
        job = db.query(MediaJob).filter_by(lesson_id=lesson, kind="renarrate").one()
        assert job.status == "failed" and "always broken" in job.last_error


def test_deleting_the_script_also_removes_the_hidden_audio(lesson):
    with SessionLocal() as db:
        script_id = narration.script_block(narration.lesson_blocks(db, lesson)).id
    assert client.delete(f"{ADMIN}/blocks/{script_id}").status_code == 204
    with SessionLocal() as db:
        assert _clips(db, lesson) == []
