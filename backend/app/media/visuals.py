"""Diagrams for lesson slides, held as a few words and drawn in code (see layouts.py).

A visual is {"type", "unit", "items": [{"label", "note", "steps", "value", "icon"?}]}:
  flow      steps in order: one chain of 2 to 6 steps, or two alternative paths
  compare   two things side by side, each with up to five points
  grid      two to six related ideas as cards (label, note)
  timeline  two to six milestones (label = when, note = what happened)
  stats     one to four key figures (label = the figure, note = what it measures)
  hub       one thing in the middle and what connects to it (the first item is the centre)
  bars      two to six figures compared
  layers    things nested inside one another, outermost first

A slide's "design" holds how it looks (layout, theme, accent, text size, motion); see
`clean_design`. Anything left at its default is not stored.
"""
from __future__ import annotations

import re

from . import design

TYPES = ("flow", "compare", "grid", "timeline", "stats", "hub", "bars", "layers")
LIMITS = {"layers": (2, 5), "flow": (1, 2), "compare": (2, 2), "bars": (2, 6), "grid": (2, 6),
          "timeline": (2, 6), "stats": (1, 4), "hub": (3, 7)}
DESIGN_CHOICES = {"theme": ("dark", "light"), "size": ("small", "large"), "motion": ("still",),
                  "icons": ("off",), "image_side": ("left",)}


def _text(value, limit: int) -> str:
    value = " ".join(str(value or "").replace("**", "").split())
    return value if len(value) <= limit else value[:limit - 1].rsplit(" ", 1)[0] + "…"


def clean(value) -> dict | None:
    """A well-formed visual, or None: something half-formed is better not drawn."""
    if not isinstance(value, dict) or value.get("type") not in TYPES:
        return None
    kind = value["type"]
    items = []
    for raw in value.get("items") or [] if isinstance(value.get("items"), list) else []:
        if not isinstance(raw, dict):
            return None
        steps = raw.get("steps") if isinstance(raw.get("steps"), list) else []
        item = {"label": _text(raw.get("label"), 44), "note": _text(raw.get("note"), 90),
                "steps": [s for s in (_text(x, 60) for x in steps) if s][:6 if kind == "flow" else 5],
                "value": None}
        if raw.get("icon") and raw["icon"] != "auto" and (raw["icon"] == "none" or raw["icon"] in design.ICONS):
            item["icon"] = raw["icon"]
        if kind == "bars":
            try:
                item["value"] = float(str(raw.get("value")).replace(",", "").rstrip("%"))
            except ValueError:
                return None
            if not 0 <= item["value"] < 1e15:
                return None
        items.append(item)
    low, high = LIMITS[kind]
    if not low <= len(items) <= high:
        return None
    if kind in ("layers", "bars", "compare", "grid", "timeline", "stats", "hub") \
            and not all(i["label"] for i in items):
        return None
    if kind == "flow" and not all(len(i["steps"]) >= 2 for i in items):
        return None
    if kind == "compare" and not all(i["steps"] for i in items):
        return None
    return {"type": kind, "unit": _text(value.get("unit"), 8), "items": items}


def _number(value: float) -> str:
    return str(int(value)) if value == int(value) else f"{value:g}"


def words(visual: dict) -> str:
    return " ".join(" ".join([i["label"], i["note"], *i["steps"],
                              "" if i["value"] is None else _number(i["value"])])
                    for i in visual["items"])


def figures_found(visual: dict, source: str) -> bool:
    """Whether every figure the visual shows appears in the source text."""
    known = set(re.findall(r"\d+(?:\.\d+)?", source.replace(",", "")))
    shown = re.findall(r"\d{2,}(?:\.\d+)?", words(visual).replace(",", ""))
    if visual["type"] == "bars":
        shown += [_number(i["value"]) for i in visual["items"]]
    return all(n in known for n in shown)


def clean_design(value) -> dict:
    """How one slide looks, keeping only what differs from the automatic choices."""
    if not isinstance(value, dict):
        return {}
    out = {key: value[key] for key, allowed in DESIGN_CHOICES.items() if value.get(key) in allowed}
    layout = value.get("layout")
    if isinstance(layout, str) and re.fullmatch(r"section|insight|concept|grid|compare|process|"
                                                r"timeline|stats|ecosystem|image", layout):
        out["layout"] = layout
    if design.is_colour(value.get("accent")):
        out["accent"] = value["accent"].upper()
    subtitle = _text(value.get("subtitle"), 120)
    if subtitle:
        out["subtitle"] = subtitle
    return out


def screen(visual: dict, *, eyebrow: str, title: str, footer: str, secs: float, counter: str = "",
           narration: str = "", brand: dict | None = None, look: dict | None = None):
    """(background, layers) for a heading and a diagram whose parts arrive in turn."""
    from . import layouts
    layout = layouts.VISUAL_LAYOUT[visual["type"]]
    ctx = layouts.make_ctx(layout, brand or design.load_brand(), look, eyebrow=eyebrow, footer=footer,
                           counter=counter, secs=secs, narration=narration)
    return layouts.visual_screen(ctx, title, visual)
