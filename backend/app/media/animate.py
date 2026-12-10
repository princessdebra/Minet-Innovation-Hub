"""Motion for lesson videos: parts of a slide arrive while the narrator talks about them.

A slide is a background plus layers (heading, cards, connectors, table rows...; layouts.py).
Each layer fades and glides in, or draws itself, at its own moment; the item being talked
about stays highlighted until the next one arrives. Only the moments of change are drawn
frame by frame (FPS a second); in between a single still is held, so a long slide costs no
more to build than a short one.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from . import deck
from .design import H, W

FPS = 25
MOVE_S = 0.56                      # how long one arrival takes
STEPS = int(MOVE_S * FPS)


@dataclass
class Layer:
    image: object                  # RGBA, as it looks on arrival (highlighted)
    xy: tuple[int, int]
    at: float                      # seconds from the start of the screen
    settled: object = None         # how it looks once the next one has arrived
    until: float | None = None     # when it settles
    shift: tuple[int, int] = (0, 28)    # where it comes from, relative to where it rests
    wipe: str = ""                 # "x" or "y": draws itself in that direction


def _ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def _arrive(x: float) -> float:
    return 1 - (1 - min(1.0, max(0.0, x))) ** 3


def _compose(base, layers: list[Layer], t: float):
    from PIL import Image
    img = base.copy()
    for layer in layers:
        if t < layer.at:
            continue
        arrived = _arrive((t - layer.at) / MOVE_S)
        art = layer.image
        if layer.settled is not None and layer.until is not None and t >= layer.until:
            mix = _ease((t - layer.until) / MOVE_S)
            art = layer.settled if mix >= 1 else Image.blend(layer.image, layer.settled, mix)
        if layer.wipe:
            if arrived < 1:
                w, h = art.size
                box = (0, 0, max(1, round(w * arrived)), h) if layer.wipe == "x" \
                    else (0, 0, w, max(1, round(h * arrived)))
                art = art.crop(box)
            img.paste(art, layer.xy, art)
            continue
        mask = art.getchannel("A")
        if arrived < 1:
            mask = mask.point(lambda a, f=arrived: int(a * f))
        x = layer.xy[0] + round(layer.shift[0] * (1 - arrived))
        y = layer.xy[1] + round(layer.shift[1] * (1 - arrived))
        img.paste(art, (x, y), mask)
    return img


def _push_in(img, amount: float):
    """The picture very slightly closer: `amount` 0.02 shows 2% less around the edges."""
    from PIL import Image
    dx, dy = W * amount / 2 / (1 + amount), H * amount / 2 / (1 + amount)
    return img.resize((W, H), Image.BICUBIC, box=(dx, dy, W - dx, H - dy))


def save_frame(img, path: Path) -> None:
    img.save(path, "JPEG", quality=93, subsampling=0)


def sequence(work: Path, prefix: str, base, layers: list[Layer], secs: float,
             previous=None, zoom: float = 0.0) -> tuple[list[tuple[str, float]], object]:
    """The frames of one screen as (file name, seconds), adding up to `secs`, and the last
    picture shown. `previous` is the picture before it, which fades into this screen.
    `zoom` pushes in gently over the whole screen (for the short opening and closing cards)."""
    from PIL import Image
    total = max(1, round(secs * FPS))                  # work in whole video frames
    moments = {0}
    for layer in layers:
        moments.add(round(layer.at * FPS))
        if layer.until is not None:
            moments.add(round(layer.until * FPS))
    moving: set[int] = set()
    for start in moments:
        moving.update(range(start, min(total, start + STEPS + 1)))
    if zoom:
        moving.update(range(total))
    changes = sorted(m for m in moving | moments if m < total)
    frames: list[tuple[str, float]] = []
    last = None
    for n, tick in enumerate(changes):
        img = _compose(base, layers, tick / FPS)
        if zoom:
            img = _push_in(img, zoom * tick / total)
        if previous is not None and tick < STEPS:
            img = Image.blend(previous, img, _ease(tick / STEPS))
        following = changes[n + 1] if n + 1 < len(changes) else total
        name = f"{prefix}-{n}.jpg"
        save_frame(img, work / name)
        frames.append((name, (following - tick) / FPS))
        last = img
    # What is left of `secs` after rounding to frames goes on the last still.
    name, held = frames[-1]
    frames[-1] = (name, max(1 / FPS, held + secs - total / FPS))
    return frames, last


def still(base, layers: list[Layer]):
    """The screen once everything has arrived and settled."""
    return _compose(base, layers, 1e9)


def timings(items: list[str], narration: str, secs: float) -> list[float]:
    """When each item should arrive: where the narration talks about it, kept in order and
    spaced out. Items the narration cannot be matched to are spread evenly. The first one
    never keeps the screen empty for long, and none lags far behind an even pace."""
    n = len(items)
    if not n:
        return []
    first, last = min(0.9, secs * 0.2), max(min(0.9, secs * 0.2), secs * 0.88)
    even = [first + (last - first) * i / n for i in range(n)]
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", narration or "") if s.strip()]
    if len(sentences) < 2:
        return even
    lengths = [len(s.split()) for s in sentences]
    total = sum(lengths) or 1
    gap = min((last - first) / n, max(1.5, secs * 0.07))
    out: list[float] = []
    at = 0
    for i, item in enumerate(items):
        wanted = deck._words(item)
        scores = [len(wanted & deck._words(s)) for s in sentences[at:]]
        best = max(scores, default=0)
        if best >= 2 or (wanted and best / len(wanted) >= 0.5):
            at += scores.index(best)
            moment = secs * sum(lengths[:at]) / total
        else:
            moment = even[i]
        low = out[-1] + gap if out else first
        high = min(last - gap * (n - 1 - i),           # leave room for the ones still to come
                   even[i] + secs * 0.12 if i else min(6.0, secs * 0.25))
        out.append(max(low, min(moment, high)))
    return out
