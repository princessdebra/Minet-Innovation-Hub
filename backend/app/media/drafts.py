"""Background drafting: readings and lesson improvements the AI writes for an administrator.

The request only queues an AiDraft row. The worker writes it later, so the page can be closed
or reloaded and the result is still there when the administrator comes back.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..lms_models import AiDraft, Course, CourseModule, Lesson
from . import deck, narration, reading, refine

log = logging.getLogger("minet.lms.drafts")
STALE_MINUTES = 10
ACTIVE = ("queued", "processing")


def on_video(db: Session, lesson: Lesson) -> str:
    blocks = narration.lesson_blocks(db, lesson.id)
    return "\n".join(" ".join([s["heading"], *s["points"], s["for"]]) for s in deck.current(blocks, lesson.title))


def _run(db: Session, draft: AiDraft) -> dict:
    lesson = db.get(Lesson, draft.lesson_id)
    module = db.get(CourseModule, lesson.module_id) if lesson else None
    course = db.get(Course, module.course_id) if module else None
    if not lesson or not course:
        raise RuntimeError("The lesson no longer exists.")
    if draft.kind == "reading":
        data = reading.draft(db, course, lesson, on_video(db, lesson), draft.text or "")
        return {"reading": data, "words": reading.words(data)}
    originals = deck.current(narration.lesson_blocks(db, lesson.id), lesson.title)
    return refine.propose(lesson.title, course.title, originals, draft.text or "")


def tick(db: Session) -> bool:
    """Write one queued draft. Returns True when one was handled."""
    stale = datetime.now() - timedelta(minutes=STALE_MINUTES)
    draft = db.scalar(select(AiDraft).where(
        (AiDraft.status == "queued") | ((AiDraft.status == "processing") & (AiDraft.started_at <= stale))
    ).order_by(AiDraft.id).limit(1))
    if draft is None:
        db.rollback()
        return False
    draft.status, draft.started_at = "processing", datetime.now()
    db.commit()                                   # the model call below can take a minute
    try:
        result = _run(db, draft)
        db.refresh(draft)
        if draft.status == "cancelled":           # an administrator cancelled while it was writing
            return True
        draft.result, draft.status, draft.error = result, "ready", None
    except (reading.ReadingError, refine.RefineError, RuntimeError) as exc:
        db.rollback()
        draft = db.get(AiDraft, draft.id)
        draft.status, draft.error = "failed", str(exc)[:500]
    except Exception:                             # never leave a draft stuck in "processing"
        log.exception("Draft %s failed", draft.id)
        db.rollback()
        draft = db.get(AiDraft, draft.id)
        draft.status, draft.error = "failed", "The AI could not write this. Try again."
    if True:
        draft.finished_at = datetime.now()
    db.commit()
    return True


def has_work(db: Session) -> bool:
    return db.scalar(select(AiDraft.id).where(AiDraft.status.in_(ACTIVE)).limit(1)) is not None
