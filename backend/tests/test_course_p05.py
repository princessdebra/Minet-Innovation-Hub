"""Course 5 (Introduction to Digital Innovation). Run with the rest: pytest -q"""
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.lms_models import Assessment, ContentBlock, Course, MediaJob
from app.media import narration
from course_builder import pick_owner, queue_videos, remove_existing
from courses import make_p05_media, make_p05_video, p05_digital_innovation as p05, p05_video_script as vscript


def test_course_text_has_no_em_or_en_dashes():
    for path in (Path(p05.__file__), Path(make_p05_media.__file__), Path(make_p05_video.__file__),
                 Path(vscript.__file__)):
        text = path.read_text(encoding="utf-8")
        assert "—" not in text and "–" not in text, path.name


def test_video_script_and_slides_are_ready_for_the_worker():
    words = sum(len(x.split()) for x in p05.VIDEO_PARAGRAPHS)
    assert 430 <= words <= 560, words                         # about 3.5 minutes spoken
    assert len(p05.VIDEO_PARAGRAPHS) == len(p05.VIDEO_SLIDES)  # one slide per spoken passage
    for slide in p05.VIDEO_SLIDES:
        assert 3 <= len(slide["heading"].split()) <= 8 or len(slide["heading"]) <= 40
        assert 3 <= len(slide["points"]) <= 5 and all(len(point) <= 110 for point in slide["points"])
    assert not any("ten types" in x.lower() and "70%" in x for x in p05.VIDEO_PARAGRAPHS)


def test_course_5_builds_with_the_expected_shape():
    with SessionLocal() as db:
        if db.scalar(select(Course.id).where(Course.title == p05.TITLE)):
            pytest.skip("Course 5 is already loaded. Leaving it alone.")
        try:
            course = p05.build(db, pick_owner(db), p05.MEDIA, publish=True, custom_video=False)
            db.commit()
            lessons = [item for m in course.modules for item in m.lessons]
            assert course.difficulty == "Explorer" and course.category == "Digital"
            assert [m.title for m in course.modules] == ["Start here", "See it in action", "Make it happen", "Check your understanding"]
            assert [item.lesson_type for item in lessons] == ["video", "slides", "reading", "reading", "reading", "assessment"]
            assert 28 <= course.estimated_minutes <= 32 and len(course.objectives) == 5
            quiz = db.scalar(select(Assessment).where(Assessment.course_id == course.id))
            assert quiz.lesson_id == lessons[-1].id and quiz.pass_percent == 70 and quiz.max_attempts == 3
            assert len(quiz.questions) == 8 and all(q.explanation for q in quiz.questions)
            assert {q.kind for q in quiz.questions} == {"single", "truefalse", "multiple"}
            for q in quiz.questions:
                ids = {o["id"] for o in q.options}
                assert set(q.correct) <= ids, q.prompt

            # the ten-slide lesson: ten short slides, each picture straight after the slide it belongs to
            slides = [b for b in lessons[1].blocks if b.block_type == "slide"]
            assert len(slides) == 10
            for b in slides:
                body = re.sub(r"<[^>]+>", " ", b.data["html"])
                assert len(body.split()) <= 40, b.title
            order = [b.block_type for b in sorted(lessons[1].blocks, key=lambda b: b.position)]
            assert all(order[i - 1] == "slide" for i, kind in enumerate(order) if kind == "image")

            # every picture is used once in the whole course, and has alt text
            pictures = [b for lesson in lessons for b in lesson.blocks if b.block_type == "image"]
            assert len(pictures) == 8 and all(b.data.get("alt") and b.data.get("asset_id") for b in pictures)
            assert len({b.data["asset_id"] for b in pictures}) == len(pictures), "a picture is used twice"
            assert len({b.data["src"] for b in pictures}) == len(pictures)

            # quick checks: each has a question, 3 or 4 options, and answers that are among the options
            checks = [b for lesson in lessons for b in lesson.blocks if b.block_type == "knowledge_check"]
            assert len(checks) == 8
            for b in checks:
                ids = {o["id"] for o in b.data["options"]}
                assert b.data["question"] and 3 <= len(ids) <= 4 and b.data["explanation"], b.data["question"]
                assert b.data["correct"] and set(b.data["correct"]) <= ids, b.data["question"]
            assert all(b.data.get("collapsed") is True for b in lessons[1].blocks if b.block_type == "notes")

            # the narrated lesson: a script and slides the worker can turn into a video
            blocks = narration.lesson_blocks(db, lessons[0].id)
            script = narration.script_block(blocks)
            assert script and script.data["narration_script"] is True
            assert script.data["spoken"] == []              # nothing recorded yet, so the worker records it
            paragraphs = narration.paragraphs_of(script)
            deck = script.data["deck"]["slides"]
            assert [s["for"] for s in deck] == paragraphs and all(s["by"] == "admin" for s in deck)
        finally:
            remove_existing(db, p05.TITLE)


def test_the_video_is_queued_for_the_worker_and_cleaned_up_with_the_course():
    with SessionLocal() as db:
        if db.scalar(select(Course.id).where(Course.title == p05.TITLE)):
            pytest.skip("Course 5 is already loaded. Leaving it alone.")
        try:
            owner = pick_owner(db)
            course = p05.build(db, owner, p05.MEDIA, publish=True, custom_video=False)
            db.commit()
            assert queue_videos(db, course, owner) == 1     # only the lesson with a script
            jobs = list(db.scalars(select(MediaJob).where(MediaJob.course_id == course.id)))
            assert [(j.kind, j.status) for j in jobs] == [("renarrate", "queued")]
            assert jobs[0].params == {"then_video": True}   # then the video is built from the new audio
        finally:
            remove_existing(db, p05.TITLE)
            assert not db.scalar(select(MediaJob.id).limit(1))


def test_explainer_script_is_consistent():
    """The words, the build-up of each slide and the drawings agree with each other."""
    assert 450 <= vscript.words() <= 700
    for slide in vscript.SLIDES:
        assert slide["key"] in make_p05_video.DRAW, slide["key"]
        assert all(0 <= b < len(slide["sentences"]) for b in slide["builds"]), slide["key"]
        assert slide["builds"] == sorted(slide["builds"]), slide["key"]
        assert len(slide["title"].split()) >= 5 or slide["key"] == "close"       # a full-sentence headline
        assert all(len(s) < 175 for s in slide["sentences"])      # short enough to caption
    assert len(vscript.transcript_paragraphs()) == len(vscript.SLIDES)


def test_every_slide_state_draws():
    """Each step of each slide can be drawn, and the frame is 1080p."""
    images = make_p05_video.state_images(Path("."))
    for si, slide in enumerate(vscript.SLIDES):
        for state in range(len(slide["builds"]) + 1):
            assert images[(si, state)].size == (1920, 1080)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="FFmpeg is not installed")
def test_a_finished_video_is_attached_with_captions_and_chapters(tmp_path):
    """Drop lesson-1-explainer.mp4 (+ .vtt, .chapters.json) into the media folder and the course uses it."""
    media = tmp_path / "p05"
    shutil.copytree(p05.MEDIA, media, ignore=shutil.ignore_patterns("lesson-1-explainer*", "voice-samples"))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=white:s=320x180:d=2",
                    "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", str(media / "lesson-1-explainer.mp4")], check=True)
    (media / "lesson-1-explainer.vtt").write_text("WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nHello\n", encoding="utf-8")
    (media / "lesson-1-explainer.chapters.json").write_text('[{"title": "One", "start": 0.0}]', encoding="utf-8")
    with SessionLocal() as db:
        if db.scalar(select(Course.id).where(Course.title == p05.TITLE)):
            pytest.skip("Course 5 is already loaded. Leaving it alone.")
        try:
            owner = pick_owner(db)
            course = p05.build(db, owner, media, publish=True)            # picks the video up by itself
            db.commit()
            first = course.modules[0].lessons[0]
            video = next(b for b in first.blocks if b.block_type == "video")
            assert video.data["video_source"] == "custom" and video.data["duration"] >= 1.5
            assert video.data["captions_src"] and video.data["chapters"] == [{"title": "One", "start": 0.0}]
            assert not narration.script_block(first.blocks)             # nothing for the platform to rebuild
            transcript = next(b for b in first.blocks if b.block_type == "notes")
            assert transcript.title == "Transcript" and transcript.data["collapsed"] is True
            assert queue_videos(db, course, owner) == 0
            assert not db.scalar(select(MediaJob.id).where(MediaJob.course_id == course.id))
        finally:
            remove_existing(db, p05.TITLE)
