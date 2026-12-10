"""Readings: extra material to read after a lesson video, with a two-question activity."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..activity import record
from ..db import get_db
from datetime import datetime, timedelta

from sqlalchemy import select

from ..lms_models import AiDraft, ReadingAnswer, Course, CourseModule, Lesson
from ..lms_services import refresh_durations
from ..media import deck, narration, reading
from ..security import get_current_user, require_permission
from .lms_catalog import _lesson_in_published_course
from ..textclean import CleanModel

router = APIRouter(prefix="/api/lms", tags=["lms-readings"])


def _lesson(db: Session, lesson_id: int) -> tuple[Lesson, Course]:
    lesson = db.get(Lesson, lesson_id)
    module = db.get(CourseModule, lesson.module_id) if lesson else None
    course = db.get(Course, module.course_id) if module else None
    if not lesson or not course:
        raise HTTPException(404, "Lesson not found")
    return lesson, course


class DraftIn(BaseModel):
    focus: str = Field("", max_length=500)


@router.post("/admin/lessons/{lesson_id}/reading/draft")
def draft_reading(lesson_id: int, payload: DraftIn, request: Request, db: Session = Depends(get_db),
                  user=Depends(require_permission("course:edit"))):
    """The AI's proposed reading for a lesson. Nothing is saved."""
    lesson, course = _lesson(db, lesson_id)
    blocks = narration.lesson_blocks(db, lesson.id)
    on_video = "\n".join(
        " ".join([s["heading"], *s["points"], s["for"]]) for s in deck.current(blocks, lesson.title))
    try:
        data = reading.draft(db, course, lesson, on_video, payload.focus)
    except reading.ReadingError as exc:
        raise HTTPException(502, str(exc))
    record(db, request, user, "admin.reading_drafted", f'Asked the AI for a reading for "{lesson.title}"',
           "lesson", lesson.id)
    db.commit()
    return {"lesson_id": lesson.id, "lesson_title": lesson.title, "reading": data,
            "words": reading.words(data)}


@router.get("/admin/lessons/{lesson_id}/reading")
def get_reading(lesson_id: int, db: Session = Depends(get_db),
                _=Depends(require_permission("course:edit"))):
    _lesson(db, lesson_id)
    block = reading.block_of(db, lesson_id)
    return {"reading": block.data if block else None}


class ReadingIn(CleanModel):
    title: str = Field("", max_length=120)
    sections: list[dict] = Field(max_length=reading.MAX_SECTIONS)
    takeaways: list[str] = Field(default_factory=list, max_length=reading.MAX_TAKEAWAYS)
    questions: list[dict] = Field(max_length=reading.QUESTIONS)
    sources: list[str] = Field(default_factory=list, max_length=10)


@router.put("/admin/lessons/{lesson_id}/reading")
def save_reading(lesson_id: int, payload: ReadingIn, request: Request, db: Session = Depends(get_db),
                 user=Depends(require_permission("course:edit"))):
    lesson, _ = _lesson(db, lesson_id)
    try:
        data = reading.clean({**payload.model_dump(), "questions": [
            {**q, "options": [o.get("text", "") if isinstance(o, dict) else o for o in q.get("options") or []],
             "correct": next((i for i, o in enumerate(q.get("options") or [])
                              if isinstance(o, dict) and o.get("id") == q.get("correct")), q.get("correct"))}
            for q in payload.questions]})
    except ValueError as exc:
        raise HTTPException(422, {"errors": {"reading": f"The reading cannot be saved: {exc}."}})
    reading.save(db, lesson, data)
    refresh_durations(db, lesson)
    record(db, request, user, "admin.reading_saved", f'Saved the reading for "{lesson.title}"',
           "lesson", lesson.id)
    db.commit()
    return {"reading": data}


@router.delete("/admin/lessons/{lesson_id}/reading", status_code=204)
def delete_reading(lesson_id: int, request: Request, db: Session = Depends(get_db),
                   user=Depends(require_permission("course:edit"))):
    lesson, _ = _lesson(db, lesson_id)
    block = reading.block_of(db, lesson_id)
    if block:
        db.delete(block)
        db.flush()
        refresh_durations(db, lesson)
        record(db, request, user, "admin.reading_deleted", f'Removed the reading from "{lesson.title}"',
               "lesson", lesson.id)
        db.commit()


class AnswerIn(BaseModel):
    question_id: int
    option: str = Field(max_length=4)


@router.post("/lessons/{lesson_id}/reading/answer")
def answer(lesson_id: int, payload: AnswerIn, db: Session = Depends(get_db),
           user=Depends(get_current_user)):
    """Check one answer of the activity. Never blocks anything: a wrong answer just shows the right one."""
    lesson, _ = _lesson_in_published_course(db, lesson_id)
    block = reading.block_of(db, lesson.id)
    if not block:
        raise HTTPException(404, "This lesson has no reading.")
    try:
        result = reading.check(block.data, payload.question_id, payload.option)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    row = db.scalar(select(ReadingAnswer).where(
        ReadingAnswer.user_id == user.id, ReadingAnswer.lesson_id == lesson.id,
        ReadingAnswer.question_id == payload.question_id))
    if row is None:                                   # the first answer is the score
        row = ReadingAnswer(user_id=user.id, lesson_id=lesson.id, question_id=payload.question_id,
                            option=payload.option, correct=result["correct"],
                            first_correct=result["correct"], attempts=1)
        db.add(row)
    else:                                             # trying again keeps the first result
        row.option, row.correct, row.attempts = payload.option, result["correct"], row.attempts + 1
        row.answered_at = datetime.now()
    db.commit()
    return {**result, "first_correct": row.first_correct, "attempts": row.attempts}


# ---- Drafts the AI writes in the background -------------------------------------------------

UNDO_DAYS = 7


def _draft_payload(d: AiDraft, lesson_title: str) -> dict:
    return {"id": d.id, "course_id": d.course_id, "lesson_id": d.lesson_id, "lesson_title": lesson_title,
            "kind": d.kind, "status": d.status, "state": d.state, "text": d.text, "error": d.error,
            "result": d.result if d.status == "ready" else None,
            "created_at": d.created_at.isoformat(timespec="seconds") if d.created_at else None}


class DraftsIn(BaseModel):
    kind: str = Field(pattern="^(reading|refine)$")
    lesson_ids: list[int] = Field(min_length=1, max_length=200)
    text: str = Field("", max_length=2000)


@router.post("/admin/courses/{course_id}/ai-drafts", status_code=201)
def queue_drafts(course_id: int, payload: DraftsIn, request: Request, db: Session = Depends(get_db),
                 user=Depends(require_permission("course:edit"))):
    """Ask the AI to write one draft per lesson. The worker writes them; nothing here waits."""
    if not db.get(Course, course_id):
        raise HTTPException(404, "Course not found")
    if payload.kind == "refine" and len(payload.text.strip()) < 5:
        raise HTTPException(422, {"errors": {"text": "Say what should change (at least a few words)."}})
    lessons = {l.id: l for l in db.scalars(
        select(Lesson).join(CourseModule, Lesson.module_id == CourseModule.id)
        .where(CourseModule.course_id == course_id, Lesson.id.in_(payload.lesson_ids)))}
    busy = set(db.scalars(select(AiDraft.lesson_id).where(
        AiDraft.course_id == course_id, AiDraft.kind == payload.kind,
        AiDraft.status.in_(("queued", "processing")))))
    made = []
    for lesson_id in payload.lesson_ids:            # keep the order the administrator saw
        lesson = lessons.get(lesson_id)
        if not lesson or lesson_id in busy:
            continue
        d = AiDraft(course_id=course_id, lesson_id=lesson_id, kind=payload.kind,
                    text=payload.text.strip(), requested_by_id=user.id)
        db.add(d)
        made.append(d)
        busy.add(lesson_id)
    record(db, request, user, "admin.ai_drafts_queued",
           f"Asked the AI for {len(made)} {payload.kind} draft(s)", "course", course_id)
    db.commit()
    return {"queued": len(made), "drafts": [_draft_payload(d, lessons[d.lesson_id].title) for d in made]}


@router.get("/admin/courses/{course_id}/ai-drafts")
def list_drafts(course_id: int, kind: str, db: Session = Depends(get_db),
                _=Depends(require_permission("course:edit"))):
    """Drafts waiting for a decision, those still being written, and recent kept improvements (for Undo)."""
    cutoff = datetime.now() - timedelta(days=UNDO_DAYS)
    rows = db.execute(select(AiDraft, Lesson.title).join(Lesson, Lesson.id == AiDraft.lesson_id).where(
        AiDraft.course_id == course_id, AiDraft.kind == kind, AiDraft.status != "cancelled",
        (AiDraft.state.is_(None))
        | ((AiDraft.state == "kept") & (AiDraft.kind == "refine") & (AiDraft.finished_at >= cutoff)))
        .order_by(AiDraft.id)).all()
    return {"drafts": [_draft_payload(d, title) for d, title in rows]}


class StateIn(BaseModel):
    state: str = Field(pattern="^(kept|discarded|undone)$")


@router.post("/admin/ai-drafts/{draft_id}/state")
def set_draft_state(draft_id: int, payload: StateIn, db: Session = Depends(get_db),
                    _=Depends(require_permission("course:edit"))):
    """Record what the administrator did with a finished draft (the content itself is saved by its own endpoint)."""
    d = db.get(AiDraft, draft_id)
    if not d or d.status != "ready":
        raise HTTPException(404, "Draft not found")
    d.state = payload.state
    db.commit()
    return {"ok": True}


@router.post("/admin/courses/{course_id}/ai-drafts/cancel")
def cancel_drafts(course_id: int, kind: str, db: Session = Depends(get_db),
                  _=Depends(require_permission("course:edit"))):
    """Stop the drafts that are still waiting or being written."""
    n = 0
    for d in db.scalars(select(AiDraft).where(AiDraft.course_id == course_id, AiDraft.kind == kind,
                                              AiDraft.status.in_(("queued", "processing")))):
        d.status, d.finished_at = "cancelled", datetime.now()
        n += 1
    db.commit()
    return {"cancelled": n}
