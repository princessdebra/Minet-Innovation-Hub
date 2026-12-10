"""Check every quiz answer against the course's own source documents.

Why: OpenMAIC's quiz writer is given only a scene title and key points, never the source
documents, so it can invent facts and mark them correct (seen live with two providers).

How: a review model answers each question *blind* (it is not told which answer is marked),
using only the documents, and must quote them for every option it calls correct. Minet
then verifies each quote really is in the documents, and compares with the marked answer.

  supported    the documents back exactly the marked answer, with verified quotes
  mismatch     the documents point to a different answer            -> blocks publishing
  unsupported  the documents do not settle a marked answer          -> blocks publishing
  unverified   agrees, but a quote could not be found: check by eye -> warning only
  confirmed    an administrator checked it and kept it

This is a safety net, not proof: an administrator still reviews every question.
"""
from __future__ import annotations

import io
import re
from datetime import datetime
from pathlib import PurePath

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config
from ..integrations.material_convert import convert as convert_material
from ..integrations.pdf_text import pdf_text
from ..lms_models import Assessment, AssessmentQuestion, MediaAsset, SourceMaterial
from ..storage import get_storage
from . import llm

BLOCKING = ("mismatch", "unsupported")
MAX_SOURCE_CHARS = 120_000
BATCH = 5

SYSTEM = (
    "You audit quiz questions against source documents. Use ONLY the documents. Never use "
    "outside knowledge. For every option of every question decide: \"correct\" (the documents "
    "show this option is a right answer to the question), \"incorrect\" (the documents show it "
    "is not), or \"not_in_source\" (the documents do not settle it). For every option you call "
    "correct, copy the supporting sentence or table row from the documents word for word into "
    "\"quote\". If a question states facts that the documents contradict, say so in \"note\". "
    "Reply with JSON only: {\"questions\": [{\"n\": number, \"options\": {\"<id>\": "
    "{\"verdict\": string, \"quote\": string}}, \"note\": string}]}")


class QuizCheckError(RuntimeError):
    pass


def _extract(filename: str, payload: bytes) -> str:
    suffix = PurePath(filename).suffix.lower()
    if suffix == ".pdf":
        return pdf_text(payload)[0]
    if suffix in (".docx", ".pptx"):
        return convert_material(filename, payload)[1].decode("utf-8", "replace")
    if suffix in (".txt", ".md", ".markdown", ".csv"):
        return payload.decode("utf-8", "replace")
    return ""


def source_text(db: Session, course_id: int) -> str:
    """The text of the course's documents. Confidential ones are never sent anywhere."""
    storage = get_storage()
    parts, seen = [], set()
    for material in db.scalars(select(SourceMaterial).where(
            SourceMaterial.course_id == course_id, SourceMaterial.deleted_at.is_(None))
            .order_by(SourceMaterial.id)):
        if material.sensitivity in config.BLOCK_GENERATION_FOR_SENSITIVITY:
            continue
        asset = db.get(MediaAsset, material.asset_id)
        if not asset or asset.checksum in seen or not storage.exists(asset.storage_key):
            continue
        seen.add(asset.checksum)
        try:
            text = _extract(asset.original_filename, storage.read_bytes(asset.storage_key))
        except Exception as exc:  # noqa: BLE001 - one unreadable file must be reported
            raise QuizCheckError(f"Could not read {asset.original_filename}: {exc}") from exc
        if text.strip():
            parts.append(f"=== DOCUMENT: {asset.original_filename} ===\n{text.strip()}")
    return "\n\n".join(parts)


def _words(text: str) -> str:
    return " " + " ".join(re.findall(r"[a-z0-9]+", (text or "").lower())) + " "


def quote_found(quote: str, source_words: str) -> bool:
    """Is the quote really in the documents? Punctuation, case, line breaks and table
    bars are ignored; a quote shortened with "..." must have every piece present."""
    pieces = [_words(p) for p in re.split(r"\.\.\.|…", quote or "")]
    pieces = [p for p in pieces if len(p.split()) >= 2]
    return bool(pieces) and all(p in source_words for p in pieces)


def _choices(question: AssessmentQuestion) -> list[dict]:
    if question.kind == "short_answer":       # judge each accepted answer
        return [{"id": f"s{i}", "text": str(a)} for i, a in enumerate(question.correct or [])]
    return list(question.options or [])


def _marked(question: AssessmentQuestion) -> set[str]:
    if question.kind == "short_answer":
        return {c["id"] for c in _choices(question)}
    return {str(c) for c in (question.correct or [])}


def judge(question: AssessmentQuestion, answer: dict | None, source_words: str) -> dict:
    verdicts = (answer or {}).get("options")
    ids = [str(c["id"]) for c in _choices(question)]
    if not isinstance(verdicts, dict) or not all(i in verdicts for i in ids):
        return {"status": "unverified",
                "message": "The check could not assess this question. Check it by eye."}
    verdict = {i: str((verdicts[i] or {}).get("verdict", "")).lower() for i in ids}
    quotes = {i: str((verdicts[i] or {}).get("quote") or "") for i in ids}
    verified = {i for i in ids if verdict[i] == "correct" and quote_found(quotes[i], source_words)}
    found = {i for i in ids if verdict[i] == "correct"}
    marked = _marked(question)
    texts = {str(c["id"]): c.get("text", "") for c in _choices(question)}
    extra = {i for i in verified if i not in marked}
    wrong = {i for i in marked if verdict.get(i) == "incorrect"}
    silent = {i for i in marked if verdict.get(i) not in ("correct", "incorrect")}
    if question.kind == "short_answer":
        wrong = wrong if not (found & marked) else set()
        silent = silent if not (found & marked) else set()
    if wrong or extra:
        status = "mismatch"
        message = "Your documents point to a different answer."
    elif silent:
        status = "unsupported"
        message = "Your documents do not back the marked answer: " + "; ".join(
            f"“{texts[i][:120]}”" for i in sorted(silent))
    elif (marked & found) - verified:
        status = "unverified"
        message = "The check agrees, but could not quote your documents. Check it by eye."
    else:
        status = "supported"
        message = "Backed by your documents."
    return {"status": status, "message": message,
            "documents_answer": [texts[i] for i in ids if i in found],
            "quotes": [quotes[i][:400] for i in ids if i in verified],
            "note": str((answer or {}).get("note") or "")[:400]}


def check_course(db: Session, course_id: int, progress=None) -> dict:
    """Check every quiz question of a course. Returns counts by status."""
    source = source_text(db, course_id)
    if not source:
        raise QuizCheckError("This course has no readable source documents to check against.")
    if len(source) > MAX_SOURCE_CHARS:
        raise QuizCheckError("The source documents are too long to check in one pass "
                             f"({len(source):,} characters; the limit is {MAX_SOURCE_CHARS:,}).")
    questions = [q for a in db.scalars(select(Assessment).where(Assessment.course_id == course_id)
                                       .order_by(Assessment.id))
                 for q in sorted(a.questions, key=lambda x: (x.position, x.id))]
    if not questions:
        raise QuizCheckError("This course has no quiz questions.")
    words = _words(source)
    counts: dict[str, int] = {}
    for start in range(0, len(questions), BATCH):
        batch = questions[start:start + BATCH]
        if progress:
            progress(f"Checking questions {start + 1}-{start + len(batch)} of {len(questions)}.")
        listing = "\n\n".join(
            f"Question {n}: {q.prompt}\n" + "\n".join(f"  [{c['id']}] {c.get('text', '')}"
                                                      for c in _choices(q))
            + ("\n  (more than one option may be correct)" if q.kind == "multiple" else "")
            for n, q in enumerate(batch, start=1))
        reply = llm.ask_json(SYSTEM, f"DOCUMENTS:\n{source}\n\nQUESTIONS:\n{listing}")
        items = reply.get("questions") if isinstance(reply, dict) else reply
        by_number = {int(i["n"]): i for i in items or [] if isinstance(i, dict) and "n" in i}
        for n, question in enumerate(batch, start=1):
            result = judge(question, by_number.get(n), words)
            if (question.source_check or {}).get("status") == "confirmed" and \
                    result["status"] != "supported":
                result = question.source_check        # an administrator already decided
            else:
                result.update(model=llm.model(), checked_at=datetime.now().isoformat(timespec="seconds"))
            question.source_check = result
            counts[result["status"]] = counts.get(result["status"], 0) + 1
        db.commit()
    return counts


def question_key(prompt: str, kind: str, options: list | None, correct: list | None) -> tuple:
    return (prompt.strip(), kind,
            tuple((str(o.get("id")), str(o.get("text", "")).strip()) for o in options or []),
            tuple(sorted(str(c) for c in correct or [])))


def blocking_questions(db: Session, course_id: int) -> list[AssessmentQuestion]:
    return [q for a in db.scalars(select(Assessment).where(Assessment.course_id == course_id))
            for q in a.questions if (q.source_check or {}).get("status") in BLOCKING]
