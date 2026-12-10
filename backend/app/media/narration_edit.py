"""Clean up an AI course's narration before its slides are written.

The generator writes narration for its own classroom: a named teacher who greets, talks about
the course and points at things on the generator's slides, which Minet does not show. The
review model rewrites each passage by the instructions in prompts/narration.md and then checks
its own rewrite for anything added. A rewrite that cannot pass is not used: the original is
kept, less the sentences that are plainly wrong here.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

from ..quality import llm

log = logging.getLogger("minet.media.narration_edit")

SYSTEM = (Path(__file__).resolve().parent / "prompts" / "narration.md").read_text(encoding="utf-8")
CHECK = (
    "You compare an edited narration with its original. List only the sentences of the EDITED "
    "text that give the listener something new: a fact, figure, name, example, cause, advice or "
    "recommendation found nowhere in the ORIGINAL, or a claim that contradicts it. Do NOT list "
    "rewording, summaries, statements combined or split, transitions, linking or framing "
    "sentences, plain consequences of what the original says, shortening or omissions. Quote "
    "each listed sentence exactly. "
    "Reply with JSON only: {\"added\": [quoted sentence from the edited text]}")
LEFTOVER = re.compile(
    r"\bI(?:'|’| a)m (?:Dr|Prof)|\bno (?:dense )?(?:mathematics|maths|coding)\b|"
    r"\bon (?:this|the) slide\b|\bon screen\b|\bon the (?:left|right)\b|"
    r"\b(?:bottom|top) of (?:this|the) slide\b|\bthis (?:bar )?chart\b", re.I)
ATTEMPTS = 3
WORDS_PER_MINUTE = 135          # a little under the narrator's pace, to leave room for pauses
SHORTEST = 0.6                  # never cut a passage below this share of its length


def factor(total_words: int, minutes: int | None) -> float:
    """How much of the narration's length fits the course's planned minutes."""
    if not minutes or not total_words:
        return 1.0
    return max(SHORTEST, min(1.0, minutes * WORDS_PER_MINUTE / total_words))


def _figures(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:[.,]\d+)*", text))


def without_leftovers(passage: str) -> str:
    sentences = re.split(r"(?<=[.!?])\s+", passage)
    kept = " ".join(s for s in sentences if not LEFTOVER.search(s))
    return kept or passage


def _narration(reply: str) -> str:
    """The narration out of a plain-text reply, without any wrapping the model put round it."""
    text = re.sub(r"^\s*```\w*|```\s*$", "", (reply or "").strip()).strip()
    if text.startswith("{"):
        try:
            text = str(llm.parse_json(text)["narration"])
        except (KeyError, TypeError) as exc:
            raise llm.ReviewModelError("The reply held no narration.") from exc
    if len(text) > 1 and text[0] == text[-1] == '"':
        text = text[1:-1]
    return " ".join(text.replace("**", "").split())


def _without(text: str, added: list) -> str:
    """A rewrite less the sentences the check found to be new."""
    def key(value: str) -> str:
        return " ".join(re.findall(r"\w+", str(value).lower()))

    flagged = [key(a) for a in added if len(key(a).split()) > 3]
    kept = [s for s in re.split(r"(?<=[.!?])\s+", text)
            if not any(key(s) and (key(s) in f or f in key(s)) for f in flagged)]
    return " ".join(kept)


def edit(passage: str, share: float = 1.0) -> str:
    target = max(40, round(len(passage.split()) * share))
    shortest = min(target, len(passage.split()))
    problem = ""
    trimmed: list[str] = []         # rewrites whose only fault could be cut out of them
    for attempt in range(1, ATTEMPTS + 1):
        try:
            new = _narration(llm.ask_text(
                SYSTEM, f"Requested word count: {target}.{problem}\n\nNarration:\n{passage}"))
            issues = []
            # The instructions put completeness before length, so running long gets more room.
            if not new or len(new.split()) > 1.4 * max(target, 40):
                issues.append(f"the length was {len(new.split())} words")
            if len(new.split()) < 0.8 * shortest:
                issues.append("too much was cut")
            if LEFTOVER.search(new):
                issues.append("do not write: " + LEFTOVER.search(new).group(0))
            if _figures(new) != _figures(passage):
                issues.append("keep exactly the original's figures")
            if not issues:
                added = llm.ask_json(CHECK, f"ORIGINAL:\n{passage}\n\nEDITED:\n{new}")["added"]
                if not added:
                    return new
                issues.append("these were not in the original: " + " | ".join(map(str, added))[:600])
                cut = _without(new, added)
                if (cut != new and len(cut.split()) >= 0.7 * shortest
                        and _figures(cut) == _figures(passage)):
                    trimmed.append(cut)
        except (llm.ReviewModelError, KeyError, TypeError) as exc:
            issues = [str(exc)]
        log.warning("Narration rewrite, attempt %s rejected: %s", attempt, "; ".join(issues)[:300])
        problem = " A previous attempt was rejected: " + "; ".join(issues) + "."
    if trimmed:
        return max(trimmed, key=lambda text: len(text.split()))
    return without_leftovers(passage)
