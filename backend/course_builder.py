"""Shared helpers for loading Innovation Academy courses from Python files.

A course file defines a title, a media folder and a build function, then calls `run_cli`:

    def build(db, owner, media_dir, publish): ...
    if __name__ == "__main__":
        run_cli(TITLE, MEDIA_DIR, build, label="Course 4")

`run_cli` handles --replace and --draft, picks the owner, and is safe to run twice.
See courses/CATALOGUE.md for how to add a course.
"""
import sys
from datetime import datetime
from pathlib import Path

from sqlalchemy import select

from app import models_all  # noqa: F401  (registers every table)
from app.db import SessionLocal
from app.importer.sanitize import sanitize_html
from app.lms_models import (Assessment, AssessmentQuestion, ContentBlock, Course, CourseModule,
                            Lesson, MediaAsset)
from app.lms_services import recalculate_course_duration, unique_slug  # noqa: F401
from app.models import User
from app.storage import get_storage

AUTHOR_PREFERENCE = ("peter.mutua@example.com", "amina.hassan@example.com")
AUTHOR_ROLES = ("InnovationAdmin", "SuperAdmin")


def asset_url(asset: MediaAsset) -> str:
    return f"/api/lms/assets/{asset.id}"


def pick_owner(db) -> User:
    for email in AUTHOR_PREFERENCE:
        user = db.scalar(select(User).where(User.email == email))
        if user:
            return user
    user = db.scalar(select(User).where(User.role.in_(AUTHOR_ROLES)).order_by(User.id))
    if not user:
        sys.exit("No Innovation admin or Super admin account found. Run init_db.py first.")
    return user


def remove_existing(db, title: str) -> bool:
    course = db.scalar(select(Course).where(Course.title == title))
    if not course:
        return False
    storage = get_storage()
    for asset in db.scalars(select(MediaAsset).where(MediaAsset.course_id == course.id)):
        storage.delete(asset.storage_key)
        db.delete(asset)
    course.thumbnail_asset_id = None
    db.flush()
    db.delete(course)
    db.commit()
    return True


def add_asset(db, course: Course, owner: User, media_dir: Path, filename: str, mime: str,
              kind: str) -> MediaAsset:
    with open(Path(media_dir) / filename, "rb") as fh:
        stored = get_storage().save_stream(f"course-{course.id}", filename, fh)
    asset = MediaAsset(
        original_filename=filename, stored_filename=stored.stored_filename,
        storage_key=stored.storage_key, mime_type=mime, size_bytes=stored.size_bytes,
        checksum=stored.checksum, kind=kind, visibility="course", course_id=course.id,
        uploaded_by_id=owner.id)
    db.add(asset)
    db.flush()
    return asset


def block(lesson: Lesson, kind: str, title=None, data=None, asset=None) -> None:
    data = dict(data or {})
    if "html" in data:
        data["html"] = sanitize_html(data["html"])
    lesson.blocks.append(ContentBlock(
        block_type=kind, title=title, data=data, asset_id=asset.id if asset else None,
        position=len(lesson.blocks)))


def media_block(lesson: Lesson, kind: str, title: str, asset: MediaAsset) -> None:
    """A video, image or document block pointing at an uploaded asset."""
    block(lesson, kind, title, {"src": asset_url(asset), "mime_type": asset.mime_type}, asset)


def video_block(lesson: Lesson, video: MediaAsset, captions: MediaAsset | None = None,
                chapters: list[dict] | None = None, duration: float | None = None,
                title: str = "Lesson video") -> None:
    """A finished video made outside the platform, with its captions and chapters.

    It is marked `custom`, so the platform never rebuilds or replaces it. Put it first in the lesson.
    """
    data = {"src": asset_url(video), "mime_type": video.mime_type, "asset_id": video.id, "video_source": "custom"}
    if captions:
        data.update(captions_src=asset_url(captions), captions_asset_id=captions.id)
    if chapters:
        data["chapters"] = chapters
    if duration:
        data["duration"] = round(duration, 2)
    block(lesson, "video", title, data, video)


def image_block(lesson: Lesson, title: str, asset: MediaAsset, alt: str, caption: str) -> None:
    """A picture with alt text and a caption. `asset_id` lets lesson videos use it on a slide."""
    block(lesson, "image", title, {"src": asset_url(asset), "mime_type": asset.mime_type,
                                   "asset_id": asset.id, "alt": alt, "caption": caption}, asset)


def check_block(lesson: Lesson, question: str, options: list[dict], correct: list[str], explanation: str,
                title: str = "Quick check") -> None:
    """A practice question inside a lesson. It is shown as a quick-check card: not graded, never saved.

    `options` come from `options(...)`, `correct` holds the option ids. More than one correct id
    makes it a "choose all that apply" question.
    """
    ids = {o["id"] for o in options}
    if not correct or not set(correct) <= ids:
        raise ValueError(f"Quick check has an answer that is not one of its options: {question!r}")
    block(lesson, "knowledge_check", title, {"question": question, "options": options, "correct": list(correct),
                                              "explanation": explanation, "text": question})


def narration_block(lesson: Lesson, paragraphs: list[str], slides: list[dict]) -> None:
    """The narration script of a video lesson, with the slides the video shows.

    One slide per paragraph: {"heading": str, "points": [str], "picture": asset id or None}.
    The slides are marked as written by an administrator, so the AI never redrafts them. The worker
    records the narration and builds the video (see queue_videos).
    """
    from app.media import narration   # imported late: only video lessons need it
    paragraphs = [" ".join(p.split()) for p in paragraphs]
    if len(paragraphs) != len(slides):
        raise ValueError("A video lesson needs exactly one slide for each narration paragraph.")
    # spoken=[] says that no audio has been recorded yet, so the worker records it. (None would mean
    # "imported with matching audio" and a silent video would be built.)
    data = narration.script_data(paragraphs, [])
    data["deck"] = {"slides": [{"for": p, "heading": s["heading"], "points": list(s["points"]),
                                "table": None, "picture": s.get("picture"), "by": "admin"}
                               for p, s in zip(paragraphs, slides)], "placed": [], "seen": []}
    lesson.blocks.append(ContentBlock(block_type="notes", title=narration.SCRIPT_TITLE, data=data,
                                      position=len(lesson.blocks)))


def queue_videos(db, course: Course, owner: User) -> int:
    """Ask the worker to record the narration and build the video of every lesson that has a script.

    It needs the worker and the narration voice (Kokoro) to be running. If either is down, the jobs
    wait and retry, so nothing is lost. Returns the number of lessons queued.
    """
    from app.media import jobs, narration
    db.flush()
    queued = 0
    for module in course.modules:
        for item in module.lessons:
            if narration.script_block(narration.lesson_blocks(db, item.id)):
                jobs.request_rebuild(db, item, owner.id, wait=True)
                queued += 1
    return queued


def lesson(module: CourseModule, title: str, kind: str, minutes: int, description: str,
           objectives=None, rule="view") -> Lesson:
    item = Lesson(title=title, lesson_type=kind, estimated_minutes=minutes,
                  description=description, objectives=objectives or [],
                  position=len(module.lessons), completion_rule=rule, is_published=True)
    module.lessons.append(item)
    return item


def add_quiz(db, course: Course, module: CourseModule, lesson_: Lesson, title: str,
             instructions: str, pass_percent: int = 70, max_attempts: int = 3) -> Assessment:
    db.flush()
    quiz = Assessment(
        course_id=course.id, module_id=module.id, lesson_id=lesson_.id, title=title,
        instructions=instructions, pass_percent=pass_percent, max_attempts=max_attempts,
        is_required_for_completion=True, is_published=True)
    db.add(quiz)
    db.flush()
    return quiz


def options(*texts):
    return [{"id": chr(97 + i), "text": t} for i, t in enumerate(texts)]


TRUE_FALSE = [{"id": "true", "text": "True"}, {"id": "false", "text": "False"}]


def add_question(quiz: Assessment, owner: User, prompt: str, kind: str, opts, correct, why: str) -> None:
    quiz.questions.append(AssessmentQuestion(
        prompt=prompt, kind=kind, options=opts, correct=correct, marks=1, explanation=why,
        position=len(quiz.questions), reviewed_by_id=owner.id))


def finish(db, course: Course, owner: User, publish: bool) -> None:
    recalculate_course_duration(db, course)
    if publish:
        course.status = "published"
        course.published_at = datetime.now()
        course.published_by_id = owner.id


def run_cli(title: str, media_dir: Path, build, label: str = "course") -> None:
    """Entry point shared by every course file. `build(db, owner, media_dir, publish)` returns the Course."""
    replace, draft = "--replace" in sys.argv, "--draft" in sys.argv
    with SessionLocal() as db:
        exists = db.scalar(select(Course.id).where(Course.title == title))
        if exists and not replace:
            print(f'"{title}" already exists. Use --replace to delete it and add it again.')
            return
        if replace and remove_existing(db, title):
            print(f"Removed the existing {label}.")
        owner = pick_owner(db)
        course = build(db, owner, Path(media_dir), not draft)
        db.commit()
        print(f'Added "{course.title}" ({course.status}), owner {owner.name}, '
              f'{course.estimated_minutes} minutes.')
