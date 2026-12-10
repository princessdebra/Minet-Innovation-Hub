"""Slide layouts for lesson videos, and the rules that choose between them.

Each layout takes a slide's own words (heading, bullets, diagram, table, picture) and returns
(background, layers): the layers arrive in turn while the narrator speaks (see animate.py).
Nothing is added to what the slide says; where the words do not carry a relationship, a
simpler layout is used.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path

from . import design
from .animate import Layer, timings
from .design import BOTTOM, H, MARGIN, TOP, W, Art

CONTENT = W - MARGIN * 2
SIZES = {"small": 0.9, "normal": 1.0, "large": 1.1}

# The layouts an administrator can choose for a slide's bullet points.
TEXT_LAYOUTS = {"auto": "Automatic", "section": "Section title", "insight": "Key insight",
                "concept": "Concept list", "grid": "Framework cards", "compare": "Comparison",
                "process": "Process steps", "timeline": "Timeline", "stats": "Key figures",
                "ecosystem": "Connected ecosystem", "image": "Picture and text"}
VISUAL_LAYOUT = {"flow": "process", "compare": "compare", "grid": "grid", "timeline": "timeline",
                 "stats": "stats", "hub": "ecosystem", "bars": "bars", "layers": "layers"}

FIGURE = re.compile(
    r"(?:(?:KES|USD|KSh)\s?|[$£€]\s?)\d[\d,.]*(?:\s?(?:million|billion|trillion|bn|m\b))?"
    r"|\d[\d,.]*\s?(?:%|percent\b|per cent\b)"
    r"|\d[\d,.]*\s?(?:million|billion|trillion|bn\b)", re.I)
DATE = re.compile(r"^(?:In |By |Since )?((?:19|20)\d{2}(?:\s?[-–]\s?(?:19|20)?\d{2})?)\b[\s:,.–-]*")
STEP = re.compile(r"^(?:(?:step|stage|phase)\s*\d+|\d+\s*[.)])[\s:.–-]*", re.I)


def split_label(point: str) -> tuple[str, str]:
    """("Claims", "digital first notice of loss") from "Claims: digital first notice of loss"."""
    head, sep, tail = point.partition(": ")
    if sep and tail.strip() and len(head) <= 44 and len(head.split()) <= 6:
        return head.strip(), tail.strip()
    return "", point.strip()


def fits(layout: str, points: list[str]) -> bool:
    """Whether a layout can show these bullets without leaving any out."""
    n = len(points)
    return {"section": n <= 2, "insight": 1 <= n <= 2, "compare": n == 2, "stats": 1 <= n <= 4,
            "grid": 2 <= n <= 6, "process": 2 <= n <= 6, "timeline": 2 <= n <= 6,
            "ecosystem": 3 <= n <= 7}.get(layout, True)


def choose(points: list[str], *, picture=None, wanted: str = "auto", previous: str = "") -> str:
    """The layout for a slide's bullets: the administrator's choice if the bullets fit it,
    otherwise decided by what the bullets are."""
    if wanted and wanted != "auto" and wanted in TEXT_LAYOUTS and fits(wanted, points):
        return wanted if wanted != "image" or picture else "concept"
    if picture:
        return "image"
    if not points:
        return "section"
    figures = [bool(FIGURE.search(p)) for p in points]
    if len(points) == 1:
        return "stats" if figures[0] else "insight"
    if all(DATE.match(p) for p in points) and fits("timeline", points):
        return "timeline"
    if all(STEP.match(p) for p in points) and fits("process", points):
        return "process"
    if len(points) <= 3 and all(figures):
        return "stats"
    if all(split_label(p)[0] for p in points):
        return "compare" if len(points) == 2 else "grid" if fits("grid", points) else "concept"
    # Two list slides in a row would look alike: short bullets can also stand as cards.
    if previous == "concept" and 3 <= len(points) <= 4 and all(len(p) <= 95 for p in points):
        return "grid"
    return "concept"


@dataclass
class Ctx:
    theme: design.Theme
    secs: float = 10.0
    narration: str = ""
    eyebrow: str = ""
    footer: str = ""
    counter: str = ""
    motion: bool = True
    scale: float = 1.0
    icons: bool = True
    image_side: str = "right"

    @property
    def family(self) -> str:
        return self.theme.brand["font"]

    def px(self, size: int) -> int:
        return round(size * self.scale)

    def art(self, width: float, height: float) -> Art:
        return Art(width, height, self.family)

    def fit(self, text: str, weight: str, sizes: tuple[int, int], width: float, lines: int,
            height: float = 1e9, leading: float = 1.3):
        big, small = self.px(sizes[0]), self.px(sizes[1])
        return design.fit(text, weight, (big, small), width, lines, self.family, height, leading)

    def moments(self, texts: list[str]) -> list[float]:
        """When each item appears: just before the narrator reaches it."""
        if not self.motion:
            return [0.0] * len(texts)
        return [max(0.35, t - 0.35) for t in timings(texts, self.narration, self.secs)]


def make_ctx(layout: str, brand: dict, look: dict | None = None, **kwargs) -> Ctx:
    """The drawing context for one slide, from the brand and the slide's own settings."""
    look = look or {}
    return Ctx(theme=design.theme_for(layout, brand, look.get("theme"), look.get("accent")),
               motion=look.get("motion") != "still", scale=SIZES.get(look.get("size"), 1.0),
               icons=look.get("icons") != "off",
               image_side="left" if look.get("image_side") == "left" else "right", **kwargs)


# ---------------------------------------------------------------------------
# shared pieces
# ---------------------------------------------------------------------------

def canvas(ctx: Ctx, motif: str = "dots"):
    """Background, section label, logo and footer: the same on every slide."""
    theme = ctx.theme
    base = design.background(theme, motif)
    if ctx.eyebrow:
        art = ctx.art(1200, 40)
        art.rect([0, 17, 40, 21], fill=theme.accent, radius=2)
        label = ctx.eyebrow.upper()
        while label and design.width_of(label, "bold", 20, ctx.family) + 2.6 * len(label) > 1100:
            label = label[:-1]
        art.text(60, 20, label, "bold", 20, theme.muted, anchor="lm", tracking=2.4)
        piece = art.done()
        base.paste(piece, (MARGIN, 82), piece)
    mark = design.logo(theme)
    if mark is not None:
        base.paste(mark, (W - MARGIN - mark.width, 100 - mark.height // 2), mark)
    art = ctx.art(CONTENT, 44)
    if ctx.footer:
        art.text(0, 30, ctx.footer.upper()[:90], "medium", 17, theme.muted, anchor="lm", tracking=1.4)
    if ctx.counter:
        art.text(CONTENT, 30, ctx.counter, "bold", 18, theme.muted, anchor="rm")
    piece = art.done()
    base.paste(piece, (MARGIN, H - 84), piece)
    return base


def heading(ctx: Ctx, title: str, subtitle: str = "", *, width: int = CONTENT, y: int = TOP,
            sizes=(62, 42), lines: int = 2) -> tuple[list[Layer], int]:
    size, rows = ctx.fit(title, "bold", sizes, width, lines, leading=1.18)
    art = ctx.art(width, len(rows) * size * 1.18 + 12)
    art.lines(0, 0, rows, "bold", size, ctx.theme.ink, leading=1.18)
    layers = [Layer(art.done(), (MARGIN, y), 0.1 if ctx.motion else 0, shift=(0, 22))]
    y += int(len(rows) * size * 1.18) + 18
    bar = ctx.art(84, 6)
    bar.rect([0, 0, 84, 6], fill=ctx.theme.accent, radius=3)
    layers.append(Layer(bar.done(), (MARGIN, y), 0.3 if ctx.motion else 0, shift=(0, 0), wipe="x"))
    y += 24
    if subtitle:
        size, rows = ctx.fit(subtitle, "regular", (28, 22), width, 2)
        art = ctx.art(width, len(rows) * size * 1.35 + 8)
        art.lines(0, 0, rows, "regular", size, ctx.theme.muted, leading=1.35)
        layers.append(Layer(art.done(), (MARGIN, y), 0.4 if ctx.motion else 0, shift=(0, 16)))
        y += int(len(rows) * size * 1.35) + 10
    return layers, y + 26


def _card(ctx: Ctx, art: Art, box, active: bool, radius: int = 22) -> None:
    theme = ctx.theme
    x0, y0, x1, y1 = box
    if not theme.dark:                                      # a soft shadow lifts light cards
        for spread, alpha in ((10, 5), (5, 8), (2, 10)):
            art.rect([x0 - spread + 4, y0 + 4, x1 + spread - 4, y1 + spread], fill=(*theme.primary, alpha),
                     radius=radius + spread)
    art.rect(box, fill=theme.active if active else theme.card,
             outline=theme.active_edge if active else theme.card_edge, width=2.5 if active else 1.5,
             radius=radius)


def _arriving(ctx: Ctx, draws: list, places: list[tuple[int, int]], texts: list[str],
              shift=(0, 26), moments: list[float] | None = None) -> list[Layer]:
    """Items that arrive highlighted and settle when the next one comes."""
    times = moments if moments is not None else ctx.moments(texts)
    layers = []
    for i, (draw, place) in enumerate(zip(draws, places)):
        later = times[i + 1] if i + 1 < len(draws) and ctx.motion else None
        layers.append(Layer(draw(ctx.motion), place, times[i], settled=draw(False) if later else None,
                            until=later, shift=shift))
    return layers


def _badge(ctx: Ctx, art: Art, x: float, y: float, r: float, number: int, icon: str, text: str,
           active: bool) -> None:
    """A round marker holding the item's icon, or its number when icons are off."""
    theme = ctx.theme
    art.circle(x, y, r, fill=theme.accent if active else (*theme.accent, 30 if not theme.dark else 52))
    colour = (255, 255, 255) if active else (255, 255, 255) if theme.dark else theme.accent
    if ctx.icons and icon != "none":
        design.draw_icon(art, icon if icon in design.ICONS else design.icon_for(text), x, y, r * 1.12, colour)
    else:
        art.text(x, y, str(number), "bold", round(r * 0.82), colour, anchor="mm")


# ---------------------------------------------------------------------------
# text layouts
# ---------------------------------------------------------------------------

def section(ctx: Ctx, title: str, subtitle: str = "", lines: list[str] | None = None, kicker: str = ""):
    base = canvas(ctx, "rings")
    width = 1240
    size, rows = ctx.fit(title, "bold", (104, 60), width, 3, leading=1.12)
    below = [x for x in [subtitle, *(lines or [])] if x]
    support = [ctx.fit(x, "regular", (34, 26), 1100, 2) for x in below[:3]]
    tall = len(rows) * size * 1.12 + sum(len(r) * s * 1.4 + 10 for s, r in support)
    y = max(230, int(540 - tall / 2))
    layers = []
    if kicker:
        art = ctx.art(width, 40)
        art.text(0, 20, kicker.upper(), "bold", 22, ctx.theme.accent, anchor="lm", tracking=3)
        layers.append(Layer(art.done(), (MARGIN, y - 78), 0.15 if ctx.motion else 0, shift=(0, 14)))
    bar = ctx.art(120, 8)
    bar.rect([0, 0, 120, 8], fill=ctx.theme.accent, radius=4)
    layers.append(Layer(bar.done(), (MARGIN, y - 28), 0.2 if ctx.motion else 0, shift=(0, 0), wipe="x"))
    art = ctx.art(width, len(rows) * size * 1.12 + 20)
    art.lines(0, 0, rows, "bold", size, ctx.theme.ink, leading=1.12)
    layers.append(Layer(art.done(), (MARGIN, y), 0.3 if ctx.motion else 0, shift=(0, 34)))
    y += int(len(rows) * size * 1.12) + 34
    for n, (s, r) in enumerate(support):
        art = ctx.art(1100, len(r) * s * 1.4 + 10)
        art.lines(0, 0, r, "regular", s, ctx.theme.muted, leading=1.4)
        layers.append(Layer(art.done(), (MARGIN, y), 0.7 + n * 0.3 if ctx.motion else 0, shift=(0, 18)))
        y += int(len(r) * s * 1.4) + 12
    return base, layers


def insight(ctx: Ctx, title: str, statement: str, support: str = ""):
    base = canvas(ctx, "rings")
    width = 1380
    size, rows = ctx.fit(statement, "medium", (76, 42), width, 5, height=440, leading=1.24)
    block = len(rows) * size * 1.24
    y = int(560 - block / 2)
    layers = []
    s, kicker = ctx.fit(title, "bold", (30, 22), width, 2)
    art = ctx.art(width, len(kicker) * s * 1.3 + 8)
    art.lines(0, 0, kicker, "bold", s, ctx.theme.accent)
    layers.append(Layer(art.done(), (MARGIN + 52, y - int(len(kicker) * s * 1.3) - 34),
                        0.15 if ctx.motion else 0, shift=(0, 14)))
    bar = ctx.art(8, block)
    bar.rect([0, 8, 8, block - 4], fill=ctx.theme.accent, radius=4)
    layers.append(Layer(bar.done(), (MARGIN, y), 0.25 if ctx.motion else 0, shift=(0, 0), wipe="y"))
    art = ctx.art(width, block + 20)
    art.lines(0, 0, rows, "medium", size, ctx.theme.ink, leading=1.24)
    layers.append(Layer(art.done(), (MARGIN + 52, y), 0.4 if ctx.motion else 0, shift=(0, 30)))
    if support:
        s, r = ctx.fit(support, "regular", (30, 22), width, 3)
        art = ctx.art(width, len(r) * s * 1.4 + 10)
        art.lines(0, 0, r, "regular", s, ctx.theme.muted, leading=1.4)
        layers.append(Layer(art.done(), (MARGIN + 52, int(y + block) + 36), ctx.moments([support])[0] + 0.6
                            if ctx.motion else 0, shift=(0, 18)))
    return base, layers


def concept(ctx: Ctx, title: str, points: list[str], subtitle: str = ""):
    """The heading holds the left of the screen; the ideas build up on the right."""
    base = canvas(ctx)
    left = 560
    layers, _ = heading(ctx, title, subtitle, width=left, y=TOP + 70, sizes=(60, 38), lines=5)
    if not points:
        return base, layers
    x, width = MARGIN + left + 80, CONTENT - left - 80
    room = BOTTOM - TOP
    inner = width - 148
    for size in (34, 31, 28, 25, 22, 20):
        size = ctx.px(size)
        items = []
        for point in points:
            label, text = split_label(point)
            rows = design.wrap(text, "regular", size, inner, ctx.family)
            head = int(size * 1.4) if label else 0
            items.append((label, rows, head, max(104, head + len(rows) * int(size * 1.36) + 44)))
        if sum(i[3] for i in items) + 14 * (len(items) - 1) <= room:
            break
    total = min(room, sum(i[3] for i in items) + 14 * (len(items) - 1))
    y = TOP + (room - total) // 2
    draws, places = [], []
    for n, ((label, rows, head, height), point) in enumerate(zip(items, points), start=1):
        if y + height > BOTTOM + 8:
            break

        def draw(active, n=n, label=label, rows=rows, head=head, height=height, point=point, size=size):
            art = ctx.art(width + 24, height + 24)
            if active:
                _card(ctx, art, [10, 6, width + 10, height + 6], True, 18)
            else:
                art.rect([126, height + 4, width + 10, height + 6], fill=ctx.theme.line)
            _badge(ctx, art, 68, 6 + height / 2, 32, n, "auto", point, active)
            top = 6 + (height - head - len(rows) * int(size * 1.36)) / 2
            if label:
                art.text(126, top, label, "bold", size, ctx.theme.ink)
            art.lines(126, top + head, rows, "regular", size,
                      ctx.theme.muted if label else ctx.theme.ink, leading=1.36)
            return art.done()

        draws.append(draw)
        places.append((x - 10, y - 6))
        y += height + 14
    return base, layers + _arriving(ctx, draws, places, points[:len(draws)], shift=(36, 0))


def grid(ctx: Ctx, title: str, items: list[tuple[str, str, str]], subtitle: str = ""):
    """Related ideas as cards; items are (label, text, icon)."""
    base = canvas(ctx)
    layers, top = heading(ctx, title, subtitle)
    n = len(items)
    cols = n if n <= 3 else 2 if n == 4 else 3
    rows = math.ceil(n / cols)
    gap = 30
    width = (CONTENT - gap * (cols - 1)) // cols
    height = min(440 if rows == 1 else 330, (BOTTOM - top - gap * (rows - 1)) // rows)
    y0 = top + max(0, (BOTTOM - top - rows * height - gap * (rows - 1)) // 2)
    side = height < 270 and cols < 3            # short cards put the marker beside the words
    draws, places, texts = [], [], []
    for i, (label, text, icon) in enumerate(items):
        def draw(active, i=i, label=label, text=text, icon=icon):
            art = ctx.art(width + 24, height + 24)
            _card(ctx, art, [10, 6, width + 10, height + 6], active)
            x, y = 44, 40
            if side:
                _badge(ctx, art, 66, 6 + height / 2, 34, i + 1, icon, f"{label} {text}", active)
                x = 128
            else:
                _badge(ctx, art, 78, 74, 34, i + 1, icon, f"{label} {text}", active)
                y = 128
            inner = width + 10 - x - 30
            tall = height + 6 - y - 20
            used = []
            if label:
                size, lines = ctx.fit(label, "bold", (34, 22), inner, 2, height=tall * (0.6 if text else 1))
                used.append((lines, "bold", size, ctx.theme.ink, 1.24))
            if text:
                left_over = tall - sum(len(u[0]) * u[2] * u[4] for u in used) - (10 if used else 0)
                size, lines = ctx.fit(text, "regular", (28 if label else 32, 18), inner, 6,
                                      height=left_over, leading=1.34)
                used.append((lines, "regular", size, ctx.theme.muted if label else ctx.theme.ink, 1.34))
            if side:
                y = 6 + (height - sum(len(u[0]) * u[2] * u[4] for u in used)) / 2
            for lines, weight, size, colour, leading in used:
                y = art.lines(x, y, lines, weight, size, colour, leading=leading) + 10
            return art.done()

        draws.append(draw)
        places.append((MARGIN + (i % cols) * (width + gap) - 10, y0 + (i // cols) * (height + gap) - 6))
        texts.append(f"{label} {text}")
    return base, layers + _arriving(ctx, draws, places, texts)


def compare(ctx: Ctx, title: str, sides: list[tuple[str, list[str]]]):
    """Two panels side by side; each point arrives under its own side."""
    base = canvas(ctx)
    layers, top = heading(ctx, title)
    gap = 56
    width = (CONTENT - gap) // 2
    room_h = BOTTOM - top
    colours = [ctx.theme.secondary, ctx.theme.accent]
    needed = max(150 + sum(len(design.wrap(p, "regular", ctx.px(32), width - 110, ctx.family)) * ctx.px(32) * 1.34 + 22
                           for p in points) for _, points in sides)
    height = int(min(room_h, max(room_h * 0.66, needed + 30)))
    labelled = any(label for label, _ in sides)
    texts = [f"{label} {' '.join(points)}" for label, points in sides for _ in [0]]
    starts = ctx.moments(texts)
    if ctx.motion:
        starts = [min(starts[0], 0.6), max(starts[1], 1.0)]
    for n, (label, points) in enumerate(sides):
        x = MARGIN + n * (width + gap)
        art = ctx.art(width + 24, height + 24)
        _card(ctx, art, [10, 6, width + 10, height + 6], False, 24)
        art.rect([40, 6, 170, 14], fill=colours[n], radius=4)
        head = 40
        if label:
            size, rows = ctx.fit(label, "bold", (38, 24), width - 70, 2)
            head = int(art.lines(46, 48, rows, "bold", size, ctx.theme.ink, leading=1.22)) + 24
            art.rect([46, head - 12, width - 26, head - 10], fill=ctx.theme.line)
        layers.append(Layer(art.done(), (x - 10, top - 6), starts[n], shift=(-30 if n == 0 else 30, 0)))
        inner = width - 110
        room = height - head - 20
        for size in (32, 29, 26, 23, 20, 18):
            size = ctx.px(size if labelled else size + 4)
            wrapped = [design.wrap(p, "regular", size, inner, ctx.family) for p in points]
            if sum(len(w) * size * 1.34 + 22 for w in wrapped) <= room:
                break
        y = top + head + 8
        until_next = starts[1] if n == 0 else ctx.secs * 0.92
        for i, rows in enumerate(wrapped):
            tall = int(len(rows) * size * 1.34) + 22
            if y + tall > top + height:
                break
            art = ctx.art(width - 40, tall)
            art.circle(10, size * 0.66, 7, fill=colours[n])
            art.lines(38, 0, rows, "regular", size, ctx.theme.ink, leading=1.34)
            at = 0.0
            if ctx.motion:
                at = starts[n] + 0.4 + (max(0.0, until_next - starts[n] - 1.0) * i / max(1, len(wrapped)))
            layers.append(Layer(art.done(), (x + 40, y), at, shift=(0, 18)))
            y += tall
    return base, layers


def process(ctx: Ctx, title: str, lanes: list[tuple[str, list[str]]]):
    """Numbered stages joined by a line that draws itself from one to the next."""
    base = canvas(ctx)
    layers, top = heading(ctx, title)
    theme = ctx.theme
    if len(lanes) == 1 and len(lanes[0][1]) <= 5 and sum(map(len, lanes[0][1])) / len(lanes[0][1]) > 72:
        return base, layers + _vertical(ctx, lanes[0][1], top)
    lane_h = (BOTTOM - top) // len(lanes)
    steps_all = [s for _, steps in lanes for s in steps]
    times = ctx.moments(steps_all)
    done = 0
    for number, (label, steps) in enumerate(lanes):
        y = top + number * lane_h
        if label:
            art = ctx.art(CONTENT, 40)
            art.text(0, 20, label.upper(), "bold", 22, theme.accent if number == len(lanes) - 1
                     else theme.muted, anchor="lm", tracking=2)
            layers.append(Layer(art.done(), (MARGIN, y), times[done], shift=(-20, 0)))
            y += 46
        n = len(steps)
        column = CONTENT // n
        r = 40 if len(lanes) == 1 else 30
        card_h = min(210 if len(lanes) == 1 else 150, lane_h - (46 if label else 0) - 2 * r - 44)
        whole = 2 * r + 28 + card_h
        if len(lanes) == 1:
            y = top + max(0, (BOTTOM - top - whole) // 2 - 20)
        line_y = y + r
        for i, step in enumerate(steps):
            at = times[done + i]
            if i:                                   # the connector reaches this stage
                span = column - 2 * r - 20
                art = ctx.art(span, 16)
                art.rect([0, 6, span - 8, 10], fill=theme.line, radius=2)
                art.polygon([(span - 14, 0), (span, 8), (span - 14, 16)], fill=theme.accent)
                layers.append(Layer(art.done(),
                                    (MARGIN + (i - 1) * column + column // 2 + r + 10, line_y - 8),
                                    max(0.0, at - 0.45) if ctx.motion else 0, shift=(0, 0), wipe="x"))
            later = times[done + i + 1] if i + 1 < n and ctx.motion else None

            def draw(active, i=i, step=step):
                art = ctx.art(column, whole + 10)
                mid = column / 2
                art.circle(mid, r, r, fill=theme.accent if active else (*theme.secondary, 255))
                art.text(mid, r, str(i + 1), "bold", round(r * 0.85), (255, 255, 255), anchor="mm")
                _card(ctx, art, [8, 2 * r + 24, column - 8, whole], active, 18)
                size, rows = ctx.fit(STEP.sub("", step), "medium", (32 if n <= 4 else 27, 17),
                                     column - 44, 6, height=card_h - 24)
                start = 2 * r + 24 + (card_h + 4 - len(rows) * size * 1.3) / 2
                art.lines(mid, start, rows, "medium", size, theme.ink, anchor="ma")
                return art.done()

            layers.append(Layer(draw(ctx.motion), (MARGIN + i * column, y), at,
                                settled=draw(False) if later else None, until=later, shift=(0, 24)))
        done += n
    return base, layers


def _vertical(ctx: Ctx, steps: list[str], top: int) -> list[Layer]:
    """Longer stages read better one under the other."""
    theme = ctx.theme
    room = BOTTOM - top
    row = min(150, room // len(steps))
    y = top + (room - row * len(steps)) // 2
    times = ctx.moments(steps)
    layers = []
    for i, step in enumerate(steps):
        if i:
            art = ctx.art(4, row - 62)
            art.rect([0, 0, 4, row - 62], fill=theme.line, radius=2)
            layers.append(Layer(art.done(), (MARGIN + 32, y + i * row - row // 2 + 31),
                                max(0.0, times[i] - 0.45) if ctx.motion else 0, shift=(0, 0), wipe="y"))
        later = times[i + 1] if i + 1 < len(steps) and ctx.motion else None

        def draw(active, i=i, step=step):
            art = ctx.art(CONTENT + 20, row)
            art.circle(34, row / 2, 30, fill=theme.accent if active else theme.secondary)
            art.text(34, row / 2, str(i + 1), "bold", 26, (255, 255, 255), anchor="mm")
            _card(ctx, art, [96, 8, CONTENT, row - 10], active, 16)
            size, rows = ctx.fit(STEP.sub("", step), "medium", (32, 20), CONTENT - 170, 3, height=row - 30)
            art.lines(130, (row - 2 - len(rows) * size * 1.3) / 2, rows, "medium", size, theme.ink)
            return art.done()

        layers.append(Layer(draw(ctx.motion), (MARGIN, y + i * row), times[i],
                            settled=draw(False) if later else None, until=later, shift=(32, 0)))
    return layers


def timeline(ctx: Ctx, title: str, items: list[tuple[str, str]]):
    """Milestones along a line, alternately above and below it."""
    base = canvas(ctx)
    layers, top = heading(ctx, title)
    theme = ctx.theme
    n = len(items)
    column = CONTENT // n
    alternate = n > 3
    line_y = (top + BOTTOM) // 2 if alternate else top + 90
    art = ctx.art(CONTENT, 6)
    art.rect([0, 0, CONTENT, 6], fill=theme.line, radius=3)
    layers.append(Layer(art.done(), (MARGIN, line_y - 3), 0.35 if ctx.motion else 0, shift=(0, 0), wipe="x"))
    times = ctx.moments([f"{when} {what}" for when, what in items])
    # A card may be wider than its column when neighbours sit on opposite sides.
    width = min(int(column * 1.7), 460) if alternate else column - 30
    room = (min(line_y - top, BOTTOM - line_y) - 56) if alternate else BOTTOM - line_y - 56
    longest = max(len(design.wrap(what, "regular", ctx.px(27), width - 52, ctx.family)) for _, what in items)
    height = int(min(room, 280, max(170, 110 + longest * ctx.px(27) * 1.3)))
    for i, (when, what) in enumerate(items):
        x = MARGIN + i * column + column // 2
        above = alternate and i % 2 == 0
        later = times[i + 1] if i + 1 < n and ctx.motion else None

        def dot(active):
            art = ctx.art(48, 48)
            art.circle(24, 24, 22, fill=(*(theme.accent if active else theme.secondary), 70))
            art.circle(24, 24, 12, fill=theme.accent if active else theme.secondary)
            return art.done()

        def draw(active, when=when, what=what, above=above):
            art = ctx.art(width, height)
            _card(ctx, art, [6, 6, width - 6, height - 6], active, 18)
            size, rows = ctx.fit(when, "bold", (44, 26), width - 52, 2)
            y = art.lines(28, 24, rows, "bold", size, theme.accent if active else theme.ink, leading=1.2) + 8
            if what:
                size, rows = ctx.fit(what, "regular", (27, 17), width - 52, 6, height=height - y - 18)
                art.lines(28, y, rows, "regular", size, theme.muted if not active else theme.ink)
            return art.done()

        left = max(MARGIN - 40, min(W - MARGIN + 40 - width, x - width // 2))
        card_y = line_y - 40 - height if above else line_y + 40
        layers.append(Layer(dot(ctx.motion), (x - 24, line_y - 24), times[i],
                            settled=dot(False) if later else None, until=later, shift=(0, 0)))
        layers.append(Layer(draw(ctx.motion), (left, card_y), times[i],
                            settled=draw(False) if later else None, until=later,
                            shift=(0, 20 if above else -20)))
    return base, layers


def stats(ctx: Ctx, title: str, items: list[tuple[str, str]]):
    """Large figures with what they measure. The figures are the slide's own."""
    base = canvas(ctx)
    layers, top = heading(ctx, title)
    theme = ctx.theme
    n = len(items)
    column = CONTENT // n
    height = BOTTOM - top
    times = ctx.moments([f"{figure} {what}" for figure, what in items])
    for i, (figure, what) in enumerate(items):
        x = MARGIN + i * column
        wide = column - 60 if n > 1 else 1200
        art = ctx.art(column if n > 1 else CONTENT, height)
        size, rows = ctx.fit(figure, "bold", (170 if n < 3 else 130, 56), wide, 1 if len(figure) < 16 else 2,
                             leading=1.1)
        text_size, text = ctx.fit(what, "regular", (34 if n < 3 else 29, 20), wide if n > 1 else 1100, 6,
                                  height=height - len(rows) * size * 1.1 - 90, leading=1.36)
        tall = len(rows) * size * 1.1 + 56 + len(text) * text_size * 1.36
        y = max(0, (height - tall) / 2 - 20)
        y = art.lines(0, y, rows, "bold", size, theme.ink, leading=1.1) + 20
        art.rect([4, y, 100, y + 7], fill=theme.accent, radius=3)
        art.lines(0, y + 36, text, "regular", text_size, theme.muted, leading=1.36)
        if i:
            rule = ctx.art(2, height - 80)
            rule.rect([0, 0, 2, height - 80], fill=theme.line)
            layers.append(Layer(rule.done(), (x - 34, top + 40), times[i], shift=(0, 0), wipe="y"))
        layers.append(Layer(art.done(), (x, top), times[i], shift=(0, 34)))
    return base, layers


def ecosystem(ctx: Ctx, title: str, items: list[tuple[str, str]]):
    """The first item is the centre; the others connect to it."""
    base = canvas(ctx)
    layers, top = heading(ctx, title)
    theme = ctx.theme
    centre, others = items[0], items[1:]
    cx, cy = W // 2, (top + BOTTOM) // 2
    node_w, node_h = 400, 130
    rx, ry = CONTENT // 2 - node_w // 2, max(120, (BOTTOM - top) // 2 - node_h // 2)
    n = len(others)
    start = -math.pi if n == 2 else -math.pi * 3 / 4 if n in (4,) else -math.pi / 2
    spots = [(cx + int(rx * math.cos(start + 2 * math.pi * i / n)),
              cy + int(ry * math.sin(start + 2 * math.pi * i / n))) for i in range(n)]
    times = ctx.moments([f"{label} {note}" for label, note in others])
    hub_r = max(80, min(150, ry - node_h // 2 - 30))
    art = ctx.art(hub_r * 2 + 40, hub_r * 2 + 40)
    mid = hub_r + 20
    art.circle(mid, mid, hub_r + 16, fill=(*theme.accent, 36))
    art.circle(mid, mid, hub_r, fill=theme.accent)
    size, rows = ctx.fit(centre[0] or centre[1], "bold", (36, 20), hub_r * 1.6, 3)
    art.lines(mid, mid - len(rows) * size * 1.25 / 2, rows, "bold", size, (255, 255, 255), anchor="ma",
              leading=1.25)
    hub = Layer(art.done(), (cx - mid, cy - mid), 0.3 if ctx.motion else 0, shift=(0, 0))
    links, nodes = [], []
    for i, ((label, note), (x, y)) in enumerate(zip(others, spots)):
        art = ctx.art(W, H)
        art.line([(cx, cy), (x, y)], fill=theme.line, width=4)
        line = art.done()
        box = line.getbbox()
        links.append(Layer(line.crop(box), (box[0], box[1]), max(0.0, times[i] - 0.4) if ctx.motion else 0,
                           shift=(0, 0)))
        later = times[i + 1] if i + 1 < n and ctx.motion else None

        def draw(active, label=label, note=note):
            art = ctx.art(node_w + 24, node_h + 24)
            # Solid under the card, so the connecting line does not show through it.
            art.rect([10, 6, node_w + 10, node_h + 6], fill=(*theme.bg[1], 255), radius=20)
            _card(ctx, art, [10, 6, node_w + 10, node_h + 6], active, 20)
            size, rows = ctx.fit(label, "bold", (30, 20), node_w - 44, 2)
            small, text = (ctx.fit(note, "regular", (22, 16), node_w - 44, 3,
                                   height=node_h - len(rows) * size * 1.25 - 24) if note else (0, []))
            y = 6 + (node_h - len(rows) * size * 1.25 - len(text) * small * 1.3) / 2
            y = art.lines(node_w / 2 + 10, y, rows, "bold", size, theme.ink, anchor="ma", leading=1.25)
            if text:
                art.lines(node_w / 2 + 10, y + 2, text, "regular", small, theme.muted, anchor="ma")
            return art.done()

        nodes.append(Layer(draw(ctx.motion), (x - node_w // 2 - 10, y - node_h // 2 - 6), times[i],
                           settled=draw(False) if later else None, until=later, shift=(0, 18)))
    return base, layers + links + [hub] + nodes


def image(ctx: Ctx, title: str, points: list[str], picture: Path, subtitle: str = ""):
    """A picture that explains, framed beside the words (or filling the slide without them)."""
    from PIL import Image, ImageOps
    base = canvas(ctx)
    with Image.open(picture) as source:
        art = ImageOps.exif_transpose(source).convert("RGBA")
    text_w = 700
    if points:
        left = ctx.image_side == "left"
        layers, y = heading(ctx, title, subtitle, width=text_w, sizes=(54, 36), lines=4)
        if left:
            for layer in layers:
                layer.xy = (W - MARGIN - text_w, layer.xy[1])
        frame_w, frame_h = CONTENT - text_w - 70, BOTTOM - TOP
        frame_x, frame_y = (MARGIN if left else W - MARGIN - frame_w), TOP
        x = W - MARGIN - text_w if left else MARGIN
        for size in (36, 32, 28, 24, 21, 19):
            size = ctx.px(size)
            wrapped = [design.wrap(p, "regular", size, text_w - 40, ctx.family) for p in points]
            if y + sum(len(w) * size * 1.36 + 24 for w in wrapped) <= BOTTOM:
                break
        y += max(0, int((BOTTOM - y - sum(len(w) * size * 1.36 + 24 for w in wrapped)) * 0.3))
        times = ctx.moments(points)
        for i, rows in enumerate(wrapped):
            tall = int(len(rows) * size * 1.36) + 24
            if y + tall > BOTTOM + 10:
                break
            piece = ctx.art(text_w, tall)
            piece.rect([0, 6, 5, tall - 20], fill=ctx.theme.accent, radius=2)
            piece.lines(30, 0, rows, "regular", size, ctx.theme.ink, leading=1.36)
            layers.append(Layer(piece.done(), (x, y), times[i], shift=(-24 if not left else 24, 0)))
            y += tall
    else:
        layers, y = heading(ctx, title, subtitle)
        frame_w, frame_h = CONTENT, BOTTOM - y
        frame_x, frame_y = MARGIN, y
    pad = 22
    art.thumbnail((frame_w - pad * 2, frame_h - pad * 2), Image.LANCZOS)
    if art.width < (frame_w - pad * 2) * 0.7 and art.height < (frame_h - pad * 2) * 0.7:
        grow = min((frame_w - pad * 2) / art.width, (frame_h - pad * 2) / art.height, 2.0)
        art = art.resize((int(art.width * grow), int(art.height * grow)), Image.LANCZOS)
    width, height = art.width + pad * 2, art.height + pad * 2
    plate = ctx.art(width + 24, height + 24)
    _card(ctx, plate, [10, 6, width + 10, height + 6], False, 24)
    plate.rect([10, 6, width + 10, height + 6], fill=(255, 255, 255, 255), radius=24)
    piece = plate.done()
    piece.alpha_composite(art, (10 + pad, 6 + pad))
    layers.append(Layer(piece, (frame_x + (frame_w - width) // 2 - 10, frame_y + (frame_h - height) // 2 - 6),
                        0.25 if ctx.motion else 0, shift=(0, 30)))
    return base, layers


def table(ctx: Ctx, title: str, rows: list[list[str]]):
    base = canvas(ctx)
    layers, top = heading(ctx, title, sizes=(54, 36))
    theme = ctx.theme
    columns = len(rows[0])
    weight = [min(60, max(10, max(len(r[c]) for r in rows))) for c in range(columns)]
    widths = [int(CONTENT * w / sum(weight)) for w in weight]
    for size in (32, 29, 26, 23, 20, 18, 16):
        size = ctx.px(size)
        line_h, pad = int(size * 1.34), max(14, size // 2 + 4)
        cells = [[design.wrap(cell, "bold" if n == 0 or c == 0 else "regular", size,
                              widths[c] - pad * 2, ctx.family)
                  for c, cell in enumerate(row)] for n, row in enumerate(rows)]
        heights = [max(1, max(len(x) for x in row)) * line_h + pad * 2 for row in cells]
        whole = all(design.width_of(word, "bold", size, ctx.family) <= widths[c] - pad * 2
                    for row in rows for c, cell in enumerate(row) for word in cell.split())
        if whole and top + sum(heights) <= BOTTOM:
            break

    def draw_row(n: int, active: bool):
        art = ctx.art(CONTENT, heights[n])
        if n == 0:
            art.rect([0, 0, CONTENT, heights[n]], fill=theme.primary if not theme.dark else theme.secondary,
                     radius=14)
        else:
            art.rect([0, 0, CONTENT, heights[n]], fill=theme.active if active else theme.card)
            art.rect([0, heights[n] - 2, CONTENT, heights[n]], fill=theme.line)
            if active:
                art.rect([0, 0, 7, heights[n]], fill=theme.accent)
        x = 0
        for c, lines in enumerate(cells[n]):
            art.lines(x + pad, pad, lines, "bold" if n == 0 or c == 0 else "regular", size,
                      (255, 255, 255) if n == 0 else theme.ink, leading=1.34)
            x += widths[c]
        return art.done()

    times = ctx.moments([" ".join(r) for r in rows[1:]])
    y = top
    for n in range(len(rows)):
        if y + heights[n] > BOTTOM + 20:
            break
        if n == 0:
            layers.append(Layer(draw_row(0, False), (MARGIN, y), 0.45 if ctx.motion else 0, shift=(0, 14)))
        else:
            later = times[n] if n < len(rows) - 1 and ctx.motion else None
            layers.append(Layer(draw_row(n, ctx.motion), (MARGIN, y), times[n - 1],
                                settled=draw_row(n, False) if later else None, until=later, shift=(-30, 0)))
        y += heights[n]
    return base, layers


def bars(ctx: Ctx, title: str, items: list[tuple[str, float]], unit: str):
    """Figures measured in the same unit; the largest in the accent colour."""
    base = canvas(ctx)
    layers, top = heading(ctx, title)
    theme = ctx.theme
    row = min(130, (BOTTOM - top) // len(items))
    y0 = top + max(0, (BOTTOM - top - row * len(items)) // 2 - 10)
    label_w, value_w = 520, 250
    room = CONTENT - label_w - value_w
    largest = max(v for _, v in items) or 1
    times = ctx.moments([label for label, _ in items])
    for n, (label, value) in enumerate(items):
        y = y0 + n * row
        size, lines = ctx.fit(label, "medium", (30, 19), label_w - 40, 2)
        art = ctx.art(label_w, row)
        art.lines(0, (row - len(lines) * size * 1.3) / 2, lines, "medium", size, theme.ink)
        layers.append(Layer(art.done(), (MARGIN, y), times[n], shift=(-24, 0)))
        length = max(10, int(room * value / largest))
        thick = min(62, row - 28)
        art = ctx.art(length, thick)
        art.rect([0, 0, length, thick], fill=theme.accent if value == largest else theme.secondary, radius=12)
        layers.append(Layer(art.done(), (MARGIN + label_w, y + (row - thick) // 2), times[n] + 0.1,
                            shift=(0, 0), wipe="x"))
        shown = str(int(value)) if value == int(value) else f"{value:g}"
        shown = f"{unit}{shown}" if unit in ("$", "KES", "USD") else f"{shown}{unit}"
        art = ctx.art(value_w, row)
        art.text(0, row / 2, shown, "bold", ctx.px(42), theme.ink, anchor="lm")
        layers.append(Layer(art.done(), (MARGIN + label_w + length + 28, y), times[n] + 0.35
                            if ctx.motion else 0, shift=(0, 0)))
    return base, layers


def nested(ctx: Ctx, title: str, items: list[tuple[str, str]]):
    """Circles inside one another, sharing their lowest point, with a key beside them."""
    base = canvas(ctx)
    layers, top = heading(ctx, title)
    theme = ctx.theme
    n = len(items)
    size = min(BOTTOM - top, 640)
    shades = [design.mix(theme.bg[1], theme.secondary, 0.25 + 0.75 * i / max(1, n - 1)) for i in range(n)]
    shades[-1] = theme.accent
    row = (BOTTOM - top) // n
    times = ctx.moments([f"{label} {note}" for label, note in items])
    for i, (label, note) in enumerate(items):
        diameter = int(size * (1 - i * 0.8 / n))
        art = ctx.art(diameter, diameter)
        art.circle(diameter / 2, diameter / 2, diameter / 2, fill=(*shades[i], 255), outline=theme.bg[0],
                   width=4)
        layers.append(Layer(art.done(), (MARGIN + (size - diameter) // 2, top + size - diameter), times[i],
                            shift=(0, 30)))
        x = MARGIN + size + 90
        width = W - MARGIN - x
        art = ctx.art(width, row)
        art.rect([0, 14, 34, 48], fill=(*shades[i], 255), radius=9)
        s, rows = ctx.fit(label, "bold", (34, 22), width - 62, 2)
        y = art.lines(62, 12, rows, "bold", s, theme.ink, leading=1.24)
        if note and row - y > 24:
            s, rows = ctx.fit(note, "regular", (25, 18), width - 62, 3, height=row - y - 6)
            art.lines(62, y + 2, rows, "regular", s, theme.muted)
        layers.append(Layer(art.done(), (x, top + i * row), times[i], shift=(30, 0)))
    return base, layers


# ---------------------------------------------------------------------------
# from slide data to a screen
# ---------------------------------------------------------------------------

def text_screen(layout: str, ctx: Ctx, title: str, points: list[str], *, subtitle: str = "",
                picture: Path | None = None):
    """A slide's heading and bullets in one of the text layouts."""
    pairs = [split_label(p) for p in points]
    if layout == "image" and picture:
        return image(ctx, title, points, picture, subtitle)
    if layout == "section":
        return section(ctx, title, subtitle, points)
    if layout == "insight":
        return insight(ctx, title, points[0], points[1] if len(points) > 1 else subtitle)
    if layout == "grid":
        return grid(ctx, title, [(a, b, "auto") for a, b in pairs], subtitle)
    if layout == "compare":
        return compare(ctx, title, [(a, [b]) for a, b in pairs])
    if layout == "process":
        return process(ctx, title, [("", points)])
    if layout == "timeline":
        items = []
        for point, (label, text) in zip(points, pairs):
            dated = DATE.match(point)
            if dated:
                items.append((dated.group(1), point[dated.end():]))
            else:
                items.append((label, text) if label else ("", point))
        return timeline(ctx, title, items)
    if layout == "stats":
        items = []
        for point in points:
            found = FIGURE.search(point)
            label, text = split_label(point)
            if found:                       # the whole sentence stays under its figure
                items.append((found.group(0).strip(), point))
            else:
                items.append((label or text, text if label else ""))
        return stats(ctx, title, items)
    if layout == "ecosystem":
        return ecosystem(ctx, title, [(a or b, b if a else "") for a, b in pairs])
    return concept(ctx, title, points, subtitle)


def visual_screen(ctx: Ctx, title: str, visual: dict):
    """A slide's diagram (see visuals.py)."""
    kind, items = visual["type"], visual["items"]
    pairs = [(i["label"], i["note"]) for i in items]
    if kind == "flow":
        return process(ctx, title, [(i["label"], i["steps"]) for i in items])
    if kind == "compare":
        return compare(ctx, title, [(i["label"], i["steps"]) for i in items])
    if kind == "grid":
        return grid(ctx, title, [(i["label"], i["note"], i.get("icon", "auto")) for i in items])
    if kind == "timeline":
        return timeline(ctx, title, pairs)
    if kind == "stats":
        return stats(ctx, title, pairs)
    if kind == "hub":
        return ecosystem(ctx, title, pairs)
    if kind == "bars":
        return bars(ctx, title, [(i["label"], i["value"]) for i in items], visual.get("unit") or "")
    return nested(ctx, title, pairs)
