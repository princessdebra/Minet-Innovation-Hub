"""Mix the order of AI-written answer options: the model tends to list the right one first.

The order is derived from the question itself, so the review screen and the imported lessons agree.
Explanations often name options by letter ("A is correct ... B is wrong"), so the letters are
rewritten to match. A question is left exactly as written when that cannot be done safely.
"""
from __future__ import annotations

import hashlib
import random
import re
import string

_GROUP = r"[A-F]\b(?:(?:,? and |,? or |, )[A-F]\b)*"
# "Option B", "answers A and C", or "B and D are wrong".
_REFERENCE = re.compile(
    rf"(?P<lead>\b(?:[Oo]ptions?|[Aa]nswers?|[Cc]hoices?) )(?P<after>{_GROUP})"
    rf"|\b(?P<before>{_GROUP})(?= (?:is|are) (?:also |not )?(?:correct|incorrect|wrong|right)\b)")
# Options that only make sense in their original place.
_POSITIONAL = re.compile(r"(?i)\b(?:all|none|both|neither) of (?:the )?(?:above|these)\b")
_NAMES_LETTERS = re.compile(r"\b(?:[Bb]oth |[Nn]either )?[A-F] (?:and|or|nor) [A-F]\b")


def shuffle_options(prompt: str, options: list[dict], correct: list[str],
                    explanation: str | None) -> tuple[list[dict], list[str], str | None]:
    """The options in a new order with ids a, b, c..., the matching answer key and explanation."""
    unchanged = (options, correct, explanation)
    texts = [str(o.get("text") or "") for o in options]
    if not 3 <= len(options) <= 6 or any(_POSITIONAL.search(t) or _NAMES_LETTERS.search(t) for t in texts):
        return unchanged
    letters = string.ascii_uppercase[:len(options)]
    if explanation:
        # A letter used some other way ("(B) misses the point") could not be rewritten.
        rest = _REFERENCE.sub(" ", explanation)
        if re.search(r"\b[B-F]\b|\(A\)", rest):
            return unchanged
    seed = hashlib.sha256("\x1f".join([prompt, *texts]).encode("utf-8")).digest()
    order = list(range(len(options)))
    random.Random(seed).shuffle(order)                  # order[new position] = old position
    moved = {letters[old]: letters[new] for new, old in enumerate(order)}
    ids = {options[old]["id"]: letters[new].lower() for new, old in enumerate(order)}

    def relabel(match: re.Match) -> str:
        group = match.group("after") or match.group("before")
        return (match.group("lead") or "") + re.sub(
            r"\b[A-F]\b", lambda m: moved.get(m.group(0), m.group(0)), group)

    return ([{**options[old], "id": letters[new].lower()} for new, old in enumerate(order)],
            sorted(ids[c] for c in correct),
            _REFERENCE.sub(relabel, explanation) if explanation else explanation)
