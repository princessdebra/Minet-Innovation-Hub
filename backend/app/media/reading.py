"""The reading that follows a lesson video: extra knowledge to read, then two activity questions.

A reading is one content block of type "reading" on the lesson. The learner's copy never holds
the answers: they are checked on the server, one question at a time (`check`), like an
assessment. A wrong answer only shows the right one; nothing here ever stops anyone going on.
"""
from __future__ import annotations

import logging
import math
import random
import re
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config
from ..lms_models import ContentBlock, Course, Lesson, MediaAsset, SourceMaterial
from ..quality import llm
from ..quality.quiz_check import _extract
from ..storage import get_storage
from ..textclean import clean_text
from . import deck

log = logging.getLogger("minet.media.reading")

SYSTEM = (Path(__file__).resolve().parent / "prompts" / "reading.md").read_text(encoding="utf-8")
BLOCK = "reading"
ATTEMPTS = 3
READ_WORDS_PER_MINUTE = 180
MAX_SECTIONS, MAX_PARAGRAPHS, MAX_PARAGRAPH_CHARS = 8, 4, 2000
MAX_TAKEAWAYS, QUESTIONS, MAX_OPTIONS = 6, 2, 4
EXCERPT_CHARS, EXCERPT_COUNT = 1400, 7
STOP = set("this that with from have they their there which would about into than then when what will "
           "been were your also more some such these those them other only over each most make like".split())
_chunks: dict[tuple, list[str]] = {}


class ReadingError(RuntimeError):
    """The message is safe to show to the administrator."""


# ---------------------------------------------------------------- source excerpts

def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{4,}", text.lower()) if w not in STOP}


def _split(text: str) -> list[str]:
    out, current = [], ""
    for para in re.split(r"\n\s*\n", text):
        para = " ".join(para.split())
        if not para:
            continue
        if current and len(current) + len(para) > EXCERPT_CHARS:
            out.append(current)
            current = ""
        current = f"{current} {para}".strip()
    if current:
        out.append(current)
    return out


def excerpts(db: Session, course_id: int, query: str) -> list[tuple[str, str]]:
    """The passages of the course's source documents closest to `query`: (file name, text)."""
    storage, scored = get_storage(), []
    wanted = _words(query)
    materials = db.scalars(select(SourceMaterial).where(
        SourceMaterial.course_id == course_id, SourceMaterial.deleted_at.is_(None)))
    for material in materials:
        if material.sensitivity in config.BLOCK_GENERATION_FOR_SENSITIVITY:
            continue
        asset = db.get(MediaAsset, material.asset_id)
        if not asset or not storage.exists(asset.storage_key):
            continue
        key = (asset.id, asset.checksum)
        if key not in _chunks:
            try:
                _chunks[key] = _split(_extract(asset.original_filename,
                                               storage.read_bytes(asset.storage_key))[:600_000])
            except Exception:  # noqa: BLE001 - an unreadable document just adds nothing
                log.warning("Could not read %s for a reading", asset.original_filename, exc_info=True)
                _chunks[key] = []
        for chunk in _chunks[key]:
            words = _words(chunk)
            if words:
                scored.append((len(words & wanted) / math.sqrt(len(words)), asset.original_filename, chunk))
    scored.sort(key=lambda item: -item[0])
    return [(name, chunk) for score, name, chunk in scored[:EXCERPT_COUNT] if score > 0]


# ---------------------------------------------------------------- shape and checks

def _text(value, limit: int) -> str:
    return clean_text(" ".join(str(value or "").replace("**", "").split()))[:limit]


def clean(raw, *, shuffle: bool = False) -> dict:
    """A well-formed reading from an AI reply or an administrator's edit; ValueError says what is wrong."""
    if not isinstance(raw, dict):
        raise ValueError("the reply was not an object")
    sections = []
    for item in raw.get("sections") or []:
        if not isinstance(item, dict):
            continue
        paragraphs = [_text(p, MAX_PARAGRAPH_CHARS) for p in item.get("paragraphs") or []]
        paragraphs = [p for p in paragraphs if p][:MAX_PARAGRAPHS]
        heading = _text(item.get("heading"), 120)
        table = deck.clean_table(item.get("table")) if item.get("table") else None
        if heading and (paragraphs or table):
            sections.append({"heading": heading, "paragraphs": paragraphs, **({"table": table} if table else {})})
    if not sections:
        raise ValueError("there was no reading text")
    questions = []
    for q in raw.get("questions") or []:
        options = [_text(o, 300) for o in (q.get("options") if isinstance(q, dict) else None) or []]
        options = [o for o in options if o][:MAX_OPTIONS]
        try:
            correct = int(q["correct"])
        except (KeyError, TypeError, ValueError):
            raise ValueError("a question has no correct answer") from None
        if not _text(q.get("prompt"), 400) or not 3 <= len(options) or not 0 <= correct < len(options):
            raise ValueError("a question needs a prompt, 3 or 4 options and a valid correct answer")
        order = list(range(len(options)))
        if shuffle:
            random.shuffle(order)
        questions.append({
            "id": len(questions) + 1, "prompt": _text(q["prompt"], 400),
            "options": [{"id": "abcd"[n], "text": options[i]} for n, i in enumerate(order)],
            "correct": "abcd"[order.index(correct)], "explanation": _text(q.get("explanation"), 500)})
    if len(questions) != QUESTIONS:
        raise ValueError(f"there must be exactly {QUESTIONS} questions")
    return {
        "title": _text(raw.get("title"), 120) or "Reading",
        "sections": sections[:MAX_SECTIONS],
        "takeaways": [t for t in (_text(x, 250) for x in raw.get("takeaways") or []) if t][:MAX_TAKEAWAYS],
        "questions": questions,
        "sources": [s for s in (_text(x, 200) for x in raw.get("sources") or []) if s][:10]}


def words(data: dict) -> int:
    parts = [p for s in data.get("sections") or [] for p in s.get("paragraphs") or []]
    parts += data.get("takeaways") or []
    return len(" ".join(parts).split())


def minutes(blocks) -> int:
    total = sum(words(b.data or {}) for b in blocks if b.block_type == BLOCK)
    return math.ceil(total / READ_WORDS_PER_MINUTE) if total else 0


def learner_view(data: dict) -> dict:
    """The reading without its answers."""
    return {**data, "questions": [
        {"id": q["id"], "prompt": q["prompt"], "options": q["options"]} for q in data.get("questions") or []]}


def check(data: dict, question_id: int, option: str) -> dict:
    question = next((q for q in data.get("questions") or [] if q["id"] == question_id), None)
    if not question or option not in [o["id"] for o in question["options"]]:
        raise ValueError("That question or answer does not exist.")
    return {"correct": option == question["correct"], "correct_option": question["correct"],
            "explanation": question.get("explanation") or ""}


def block_of(db: Session, lesson_id: int) -> ContentBlock | None:
    return db.scalar(select(ContentBlock).where(ContentBlock.lesson_id == lesson_id,
                                                ContentBlock.block_type == BLOCK))


def save(db: Session, lesson: Lesson, data: dict) -> ContentBlock:
    block = block_of(db, lesson.id)
    if block is None:
        last = db.scalar(select(ContentBlock.position).where(ContentBlock.lesson_id == lesson.id)
                         .order_by(ContentBlock.position.desc()).limit(1))
        block = ContentBlock(lesson_id=lesson.id, block_type=BLOCK, title=data["title"],
                             position=(last or 0) + 1, data=data)
        db.add(block)
    else:
        block.title, block.data = data["title"], data
    db.flush()
    return block


# ---------------------------------------------------------------- the AI draft

def draft(db: Session, course: Course, lesson: Lesson, on_video: str, focus: str = "") -> dict:
    """A proposed reading (not saved). Raises ReadingError."""
    if not llm.configured():
        raise ReadingError("No review model is configured (REVIEW_AI_BASE_URL, REVIEW_AI_MODEL), "
                           "so the AI cannot write a reading. You can write one by hand instead.")
    found = excerpts(db, course.id, f"{lesson.title} {on_video}")
    material = "\n\n".join(f"[{name}]\n{text}" for name, text in found) or "(no excerpts found)"
    request = (f"Course: {course.title}\nAudience: {course.target_audience or 'colleagues'}\n"
               f"Lesson: {lesson.title}\n"
               + (f"FOCUS: {focus.strip()}\n" if focus.strip() else "")
               + f"\nWhat the video already says:\n{on_video[:6000]}\n\nSource excerpts:\n{material}")
    problem = ""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            data = clean(llm.ask_json(SYSTEM, request + problem), shuffle=True)
            if words(data) < 250:
                raise ValueError("the reading was too short (aim for 450 to 800 words)")
            data["sources"] = [s for s in data["sources"] if s in {n for n, _ in found}]
            return data
        except (llm.ReviewModelError, ValueError) as exc:
            log.warning("Reading for %r, attempt %s rejected: %s", lesson.title, attempt, exc)
            problem = f"\n\nYour previous reply was rejected because {exc}. Reply again, correctly."
    raise ReadingError(f"The AI could not write a usable reading for this lesson. Try again.")
