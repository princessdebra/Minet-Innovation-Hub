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
AUTHOR_ROLES = ("CourseAuthor", "LearningAdmin", "InnovationAdmin")


def asset_url(asset: MediaAsset) -> str:
    return f"/api/lms/assets/{asset.id}"


def pick_owner(db) -> User:
    for email in AUTHOR_PREFERENCE:
        user = db.scalar(select(User).where(User.email == email))
        if user:
            return user
    user = db.scalar(select(User).where(User.role.in_(AUTHOR_ROLES)).order_by(User.id))
    if not user:
        sys.exit("No course author or admin account found. Run init_db.py first.")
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
