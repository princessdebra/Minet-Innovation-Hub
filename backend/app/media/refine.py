"""Improve a lesson that already exists, from an administrator's instruction.

Nothing here saves anything: it proposes new slides and narration, and the administrator reads
them and chooses which lessons to keep. A kept proposal is saved through the same route as a
hand edit of the slides, so the voice and video are updated the usual way.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from ..quality import llm
from . import deck, narration, visuals
from .narration_edit import LEFTOVER

log = logging.getLogger("minet.media.refine")

SYSTEM = (Path(__file__).resolve().parent / "prompts" / "refine.md").read_text(encoding="utf-8")
ATTEMPTS = 3
MAX_NARRATION = 4000
MAX_EXTRA_SLIDES = 8


class RefineError(RuntimeError):
    """The message is safe to show to the administrator."""


def _figures(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:[.,]\d+)*", text))


def _shown(slide: dict) -> dict:
    return {"heading": slide["heading"], "points": slide["points"], "table": slide.get("table"),
            "narration": slide["for"], "visual": slide.get("visual"),
            "picture": slide.get("picture"), "design": slide.get("design")}


def _text(slide: dict) -> str:
    rows = " ".join(" ".join(r) for r in slide.get("table") or [])
    return " ".join([slide["heading"], *slide["points"], slide["narration"], rows,
                     json.dumps(slide.get("visual") or "")])


def _build(reply, originals: list[dict]) -> tuple[list[dict], str]:
    """Check a model reply and turn it into slides; raises ValueError saying what is wrong."""
    if not isinstance(reply, dict) or not isinstance(reply.get("slides"), list):
        raise ValueError("the reply had no list of slides")
    rows = reply["slides"]
    if not rows or len(rows) > min(narration.MAX_PARAGRAPHS, len(originals) + MAX_EXTRA_SLIDES):
        raise ValueError(f"it returned {len(rows)} slides for {len(originals)}")
    slides = []
    for number, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            raise ValueError(f"slide {number} is not an object")
        spoken = " ".join(str(row.get("narration") or "").split())
        heading, points = deck.clean(str(row.get("heading") or ""),
                                     row.get("points") if isinstance(row.get("points"), list) else [])
        if not spoken or not heading:
            raise ValueError(f"slide {number} has no heading or narration")
        if len(spoken) > MAX_NARRATION:
            raise ValueError(f"slide {number}'s narration is over {MAX_NARRATION} characters")
        source = row.get("from")
        base = originals[source - 1] if isinstance(source, int) and 1 <= source <= len(originals) else None
        slide = {"from": source if base else None, "heading": heading, "points": points,
                 "narration": spoken,
                 "table": (deck.clean_table(row["table"]) or None) if "table" in row else
                 (base or {}).get("table"),
                 "visual": (visuals.clean(row["visual"]) if row["visual"] else None)
                 if "visual" in row else (base or {}).get("visual"),
                 "picture": (base or {}).get("picture"), "design": (base or {}).get("design")}
        if row.get("visual") and slide["visual"] is None and base:
            slide["visual"] = base.get("visual")        # a diagram that cannot be drawn is not swapped in
        slides.append(slide)
    return slides, str(reply.get("summary") or "").strip()[:600]


def _same(new: dict, old: dict) -> bool:
    return (new["heading"], new["points"], new["narration"], new.get("table"), new.get("visual")) == (
        old["heading"], old["points"], old["for"], old.get("table"), old.get("visual"))


def propose(lesson_title: str, course_title: str, originals: list[dict], instruction: str) -> dict:
    """{summary, slides, original, warnings, changed}. Raises RefineError."""
    if not llm.configured():
        raise RefineError("No review model is configured (REVIEW_AI_BASE_URL, REVIEW_AI_MODEL), "
                          "so the AI cannot improve lessons.")
    if not originals:
        raise RefineError("This lesson has no slides yet.")
    rows = [{"n": i + 1, "heading": s["heading"], "points": s["points"], "table": s.get("table"),
             "visual": s.get("visual"), "narration": s["for"]} for i, s in enumerate(originals)]
    request = (f"Course: {course_title}\nLesson: {lesson_title}\n\nInstruction:\n{instruction.strip()}\n\n"
               f"The lesson's {len(rows)} slides:\n{json.dumps(rows, ensure_ascii=False)}")
    problem = ""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            slides, summary = _build(llm.ask_json(SYSTEM, request + problem), originals)
            break
        except (llm.ReviewModelError, ValueError) as exc:
            log.warning("Refining %r, attempt %s rejected: %s", lesson_title, attempt, exc)
            problem = f"\n\nYour previous reply was rejected because {exc}. Reply again, correctly."
            if attempt == ATTEMPTS:
                raise RefineError(f"The AI could not produce a usable result for this lesson ({exc}). "
                                  "Try again, or word the instruction differently.") from exc

    changed_flags = [not (s["from"] and _same(s, originals[s["from"] - 1])) for s in slides]
    for slide, changed in zip(slides, changed_flags):
        slide["changed"] = changed
    removed = len(originals) - len({s["from"] for s in slides if s["from"]})
    known = _figures(" ".join(_text({**s, "narration": s["for"]}) for s in originals) + " " + instruction)
    warnings = []
    for number, slide in enumerate(slides, start=1):
        if not slide["changed"]:
            continue
        new = sorted(_figures(_text(slide)) - known)
        if new:
            warnings.append(f"Slide {number} has figures that were not in the lesson or your "
                            f"instruction: {', '.join(new[:6])}. Check them before keeping this.")
        match = LEFTOVER.search(slide["narration"])
        if match:
            warnings.append(f"Slide {number}'s narration mentions the screen (\"{match.group(0)}\").")
    return {"summary": summary, "slides": slides, "warnings": warnings,
            "original": [_shown(s) for s in originals],
            "changed": sum(changed_flags) + removed}
