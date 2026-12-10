"""Editing what a lesson's voice says.

The narration script is a `notes` block, one paragraph per spoken passage, followed by one
audio clip per paragraph. Saving an edited script queues a `renarrate` media job: changed
paragraphs are recorded again with the same local voice (Kokoro, free), unchanged ones keep
their clips, and then the lesson video is rebuilt. Audio, captions and video stay in step.
The old audio is replaced only after every new clip has been recorded.
"""
from __future__ import annotations

import html
import os
import re

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import docker_reachable
from ..lms_models import ContentBlock, Lesson

SCRIPT_TITLE = "Narration"
MAX_PARAGRAPH_CHARS = 5000
MAX_PARAGRAPHS = 60


class NarrationError(RuntimeError):
    pass


def voice_url() -> str:
    return docker_reachable((os.getenv("KOKORO_URL", "http://127.0.0.1:8880/v1") or "").rstrip("/"))


# The voices an administrator can choose from (samples: frontend/src/assets/voices).
VOICES = {
    "bm_george": "George (British man)",
    "bm_fable": "Fable (British man)",
    "bf_emma": "Emma (British woman)",
    "bf_isabella": "Isabella (British woman)",
    "am_michael": "Michael (American man)",
    "af_heart": "Heart (American woman)",
    "af_bella": "Bella (American woman)",
}
# Audio that does not say which voice it is in: recorded before voices could be chosen,
# or imported with a generated course.
UNMARKED_VOICE = "af_heart"


def default_voice() -> str:
    return os.getenv("KOKORO_VOICE") or "bm_george"


def course_voice(course) -> str:
    return (course.narrator_voice if course else None) or default_voice()


def clip_voice(block: ContentBlock) -> str:
    return (block.data or {}).get("voice") or UNMARKED_VOICE


def voice_available() -> bool:
    if not voice_url():
        return False
    try:
        return httpx.get(f"{voice_url()}/models", timeout=3).status_code == 200
    except httpx.HTTPError:
        return False


def synthesize(text: str, voice: str) -> bytes:
    """One MP3 clip for one paragraph."""
    if not voice_url():
        raise NarrationError("No narration voice is configured (KOKORO_URL).")
    try:
        r = httpx.post(f"{voice_url()}/audio/speech", timeout=600, json={
            "model": "kokoro-v1", "voice": voice, "input": text,
            "response_format": "mp3"})
    except httpx.HTTPError as exc:
        raise NarrationError(f"Cannot reach the narration voice at {voice_url()}: {exc}") from exc
    if r.status_code != 200 or not r.content:
        raise NarrationError(f"The narration voice failed ({r.status_code}).")
    return r.content


def split_script(text: str) -> list[str]:
    """Paragraphs are separated by a blank line."""
    parts = re.split(r"\n\s*\n", (text or "").replace("\r\n", "\n"))
    return [" ".join(p.split()) for p in parts if p.strip()]


def lesson_blocks(db: Session, lesson_id: int) -> list[ContentBlock]:
    return list(db.scalars(select(ContentBlock).where(ContentBlock.lesson_id == lesson_id)
                           .order_by(ContentBlock.position, ContentBlock.id)))


def is_clip(block: ContentBlock) -> bool:
    return block.block_type == "audio" and str((block.data or {}).get("narration")).lower() == "true"


def script_block(blocks: list[ContentBlock]) -> ContentBlock | None:
    """The narration script -- not any other note that happens to come first."""
    notes = [b for b in blocks if b.block_type == "notes"]
    for b in notes:
        if (b.data or {}).get("narration_script") or (b.title or "").strip() == SCRIPT_TITLE:
            return b
    has_clips = any(is_clip(b) for b in blocks)
    return notes[0] if has_clips and len(notes) == 1 else None


def paragraphs_of(block: ContentBlock | None) -> list[str]:
    if not block:
        return []
    raw = (block.data or {}).get("html") or ""
    paras = [" ".join(html.unescape(re.sub(r"<[^>]+>", "", p)).split())
             for p in re.findall(r"<p>(.*?)</p>", raw, flags=re.S)]
    paras = [p for p in paras if p]
    return paras or split_script((block.data or {}).get("text") or "")


def script_data(paragraphs: list[str], spoken: list[str] | None,
                previous: dict | None = None) -> dict:
    """Block data for a script. `spoken` is what the current audio clips actually say.
    The video slides (`deck`) are carried over from `previous`."""
    data = {"html": "".join(f"<p>{html.escape(p)}</p>" for p in paragraphs),
            "text": "\n\n".join(paragraphs), "narration_script": True}
    if spoken is not None:
        data["spoken"] = spoken
    if previous and previous.get("deck"):
        data["deck"] = previous["deck"]
    return data


def save_script(db: Session, lesson: Lesson, text: str) -> tuple[ContentBlock, list[str]]:
    paragraphs = split_script(text)
    if not paragraphs:
        raise NarrationError("Write what the narrator should say.")
    if len(paragraphs) > MAX_PARAGRAPHS:
        raise NarrationError(f"A lesson can have at most {MAX_PARAGRAPHS} paragraphs.")
    if any(len(p) > MAX_PARAGRAPH_CHARS for p in paragraphs):
        raise NarrationError(f"Keep each paragraph under {MAX_PARAGRAPH_CHARS} characters.")
    blocks = lesson_blocks(db, lesson.id)
    block = script_block(blocks)
    clips = [b for b in blocks if is_clip(b)]
    if block:
        # Remember what the existing clips say, before the script changes.
        spoken = (block.data or {}).get("spoken")
        if spoken is None:
            old = paragraphs_of(block)
            spoken = old if len(old) == len(clips) else []
        block.data = script_data(paragraphs, spoken, block.data)
        block.needs_review = False
    else:
        position = max((b.position for b in blocks), default=-1) + 1
        block = ContentBlock(lesson_id=lesson.id, block_type="notes", title=SCRIPT_TITLE,
                             position=position, data=script_data(paragraphs, []))
        db.add(block)
    db.flush()
    return block, paragraphs
