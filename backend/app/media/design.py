"""The look of lesson videos: brand settings, colours, type, drawing and icons.

Everything on a slide is drawn here and in layouts.py from the slide's own data, so a slide
stays editable and its video can always be made again. Shapes are drawn at twice the size and
scaled down, which gives smooth edges.
"""
from __future__ import annotations

import json
import math
import re
from functools import lru_cache
from pathlib import Path

from .. import config

W, H = 1920, 1080
MARGIN = 144
TOP = 190                   # headings start here
BOTTOM = 912                # content ends here: captions and the footer live below
SS = 2                      # supersampling for smooth edges

FONT_DIR = Path(__file__).resolve().parent / "fonts"
FAMILIES = {"inter": "Inter.ttf", "manrope": "Manrope.ttf", "jakarta": "PlusJakartaSans.ttf"}
FAMILY_NAMES = {"inter": "Inter", "manrope": "Manrope", "jakarta": "Plus Jakarta Sans"}
WEIGHTS = {"light": 300, "regular": 420, "medium": 560, "bold": 700}

BRAND_DIR = config.BACKEND_ROOT / "var" / "video-brand"
ASSETS = Path(__file__).resolve().parent.parent / "assets" / "certificate"
DEFAULT_BRAND = {"primary": "#0B1630", "accent": "#E21A22", "secondary": "#4C74B9",
                 "font": "inter", "theme": "mixed", "footer": "Minet Innovation Hub", "logo": ""}


# ---------------------------------------------------------------------------
# brand
# ---------------------------------------------------------------------------

def is_colour(value) -> bool:
    return isinstance(value, str) and bool(re.fullmatch(r"#[0-9A-Fa-f]{6}", value))


def clean_brand(value: dict) -> dict:
    """A complete, usable brand from whatever was stored or sent."""
    brand = dict(DEFAULT_BRAND)
    for key in ("primary", "accent", "secondary"):
        if is_colour(value.get(key)):
            brand[key] = value[key].upper()
    if value.get("font") in FAMILIES:
        brand["font"] = value["font"]
    if value.get("theme") in ("mixed", "dark", "light"):
        brand["theme"] = value["theme"]
    if isinstance(value.get("footer"), str):
        brand["footer"] = " ".join(value["footer"].split())[:60]
    logo = str(value.get("logo") or "")
    brand["logo"] = logo if re.fullmatch(r"logo\.(png|jpg|jpeg|webp)", logo) else ""
    return brand


def load_brand() -> dict:
    try:
        stored = json.loads((BRAND_DIR / "brand.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        stored = {}
    return clean_brand(stored if isinstance(stored, dict) else {})


def save_brand(value: dict) -> dict:
    brand = clean_brand(value)
    BRAND_DIR.mkdir(parents=True, exist_ok=True)
    (BRAND_DIR / "brand.json").write_text(json.dumps(brand, indent=2), encoding="utf-8")
    return brand


# ---------------------------------------------------------------------------
# colour and themes
# ---------------------------------------------------------------------------

def rgb(value: str) -> tuple[int, int, int]:
    return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))


def mix(a, b, share: float) -> tuple[int, int, int]:
    """`share` of the way from colour a to colour b."""
    return tuple(round(x + (y - x) * share) for x, y in zip(a[:3], b[:3]))


def with_alpha(colour, alpha: int) -> tuple[int, int, int, int]:
    return (*colour[:3], alpha)


class Theme:
    def __init__(self, dark: bool, brand: dict, accent: str | None = None):
        self.dark, self.brand = dark, brand
        self.primary = rgb(brand["primary"])
        self.accent = rgb(accent if is_colour(accent) else brand["accent"])
        self.secondary = rgb(brand["secondary"])
        white = (255, 255, 255)
        if dark:
            self.bg = (mix(self.primary, (0, 0, 0), 0.22), mix(self.primary, self.secondary, 0.16))
            self.ink, self.muted = (244, 247, 252), (163, 178, 204)
            self.card, self.card_edge = (255, 255, 255, 16), (255, 255, 255, 34)
            self.active, self.active_edge = (255, 255, 255, 30), with_alpha(self.accent, 255)
            self.line = (255, 255, 255, 52)
        else:
            self.bg = (white, mix(white, self.primary, 0.07))
            self.ink, self.muted = self.primary, mix(self.primary, white, 0.34)
            self.card, self.card_edge = (255, 255, 255, 255), (*mix(white, self.primary, 0.11), 255)
            self.active, self.active_edge = (*mix(white, self.accent, 0.055), 255), with_alpha(self.accent, 255)
            self.line = (*mix(white, self.primary, 0.16), 255)


DARK_LAYOUTS = {"cover", "summary", "section", "insight", "stats", "process", "timeline"}


def theme_for(layout: str, brand: dict, choice: str | None = None, accent: str | None = None) -> Theme:
    """The slide's own choice, else the brand's; "mixed" picks by the kind of slide."""
    choice = choice if choice in ("dark", "light") else brand["theme"]
    dark = choice == "dark" or (choice == "mixed" and layout in DARK_LAYOUTS)
    return Theme(dark, brand, accent)


# ---------------------------------------------------------------------------
# type
# ---------------------------------------------------------------------------

@lru_cache(maxsize=256)
def font(weight: str, size: int, family: str = "inter"):
    from PIL import ImageFont
    face = ImageFont.truetype(str(FONT_DIR / FAMILIES.get(family, FAMILIES["inter"])), size)
    wanted = WEIGHTS.get(weight, WEIGHTS["regular"])
    values = []
    for axis in face.get_variation_axes():
        name = axis["name"].decode() if isinstance(axis["name"], bytes) else str(axis["name"])
        if "eight" in name:
            values.append(max(axis["minimum"], min(axis["maximum"], wanted)))
        else:                                       # optical size follows the text size
            values.append(max(axis["minimum"], min(axis["maximum"], size)))
    face.set_variation_by_axes(values)
    return face


def width_of(text: str, weight: str, size: int, family: str) -> float:
    return font(weight, size, family).getlength(text)


def wrap(text: str, weight: str, size: int, width: float, family: str) -> list[str]:
    lines: list[str] = []
    for paragraph in str(text).split("\n"):
        line = ""
        for word in paragraph.split():
            trial = f"{line} {word}".strip()
            if width_of(trial, weight, size, family) <= width:
                line = trial
                continue
            if line:
                lines.append(line)
            while width_of(word, weight, size, family) > width and len(word) > 4:
                cut = len(word) - 1             # a single word wider than its box is broken
                while cut > 3 and width_of(word[:cut] + "-", weight, size, family) > width:
                    cut -= 1
                lines.append(word[:cut] + "-")
                word = word[cut:]
            line = word
        if line:
            lines.append(line)
    return lines


def fit(text: str, weight: str, sizes: tuple[int, int], width: float, max_lines: int,
        family: str, height: float = 1e9, leading: float = 1.3) -> tuple[int, list[str]]:
    """The largest size in (biggest, smallest) at which the text fits; else cut with an ellipsis."""
    biggest, smallest = sizes
    size = biggest
    while True:
        lines = wrap(text, weight, size, width, family)
        # A word broken in two counts against a size: try a smaller one first.
        broken = any(line.endswith("-") for line in lines) and "-" not in text
        if len(lines) <= max_lines and len(lines) * size * leading <= height and not broken:
            return size, lines
        if size <= smallest:
            break
        size = max(smallest, size - 2)
    keep = max(1, min(max_lines, int(height // (size * leading))))
    if len(lines) > keep:
        last = lines[keep - 1]
        while last and width_of(last + "…", weight, size, family) > width:
            last = last[:-1]
        lines = [*lines[:keep - 1], last.rstrip() + "…"]
    return size, lines


# ---------------------------------------------------------------------------
# drawing
# ---------------------------------------------------------------------------

class Art:
    """A transparent piece of a slide, drawn in slide units at twice the resolution."""

    def __init__(self, width: float, height: float, family: str):
        from PIL import Image, ImageDraw
        self.w, self.h = max(1, math.ceil(width)), max(1, math.ceil(height))
        self.family = family
        self.img = Image.new("RGBA", (self.w * SS, self.h * SS), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.img)

    def _over(self, paint) -> None:
        """Blend a translucent shape over what is there, instead of replacing it."""
        from PIL import Image, ImageDraw
        layer = Image.new("RGBA", self.img.size, (0, 0, 0, 0))
        paint(ImageDraw.Draw(layer))
        self.img.alpha_composite(layer)
        self.d = ImageDraw.Draw(self.img)

    def rect(self, box, *, fill=None, outline=None, width: float = 1, radius: float = 0) -> None:
        scaled = [v * SS for v in box]
        scaled[2] -= 1
        scaled[3] -= 1
        if scaled[2] <= scaled[0] or scaled[3] <= scaled[1]:
            return
        self._over(lambda d: d.rounded_rectangle(
            scaled, radius=radius * SS, fill=fill, outline=outline,
            width=max(1, round(width * SS)) if outline else 1))

    def circle(self, x, y, r, *, fill=None, outline=None, width: float = 1) -> None:
        box = [(x - r) * SS, (y - r) * SS, (x + r) * SS - 1, (y + r) * SS - 1]
        self._over(lambda d: d.ellipse(box, fill=fill, outline=outline,
                                       width=max(1, round(width * SS))))

    def arc(self, x, y, r, start, end, *, fill, width: float = 2) -> None:
        box = [(x - r) * SS, (y - r) * SS, (x + r) * SS, (y + r) * SS]
        self._over(lambda d: d.arc(box, start, end, fill=fill, width=max(1, round(width * SS))))

    def line(self, points, *, fill, width: float = 2) -> None:
        scaled = [(x * SS, y * SS) for x, y in points]
        self._over(lambda d: d.line(scaled, fill=fill, width=max(1, round(width * SS)), joint="curve"))

    def polygon(self, points, *, fill) -> None:
        self._over(lambda d: d.polygon([(x * SS, y * SS) for x, y in points], fill=fill))

    def text(self, x, y, value: str, weight: str, size: int, fill, *, anchor: str = "la",
             tracking: float = 0) -> None:
        face = font(weight, size * SS, self.family)
        if not tracking:
            self.d.text((x * SS, y * SS), value, font=face, fill=fill, anchor=anchor)
            return
        total = face.getlength(value) + tracking * SS * max(0, len(value) - 1)
        left = x * SS - (total / 2 if anchor[0] == "m" else total if anchor[0] == "r" else 0)
        for letter in value:
            self.d.text((left, y * SS), letter, font=face, fill=fill, anchor="l" + anchor[1])
            left += face.getlength(letter) + tracking * SS

    def lines(self, x, y, lines: list[str], weight: str, size: int, fill, *, leading: float = 1.3,
              anchor: str = "la") -> float:
        for line in lines:
            self.text(x, y, line, weight, size, fill, anchor=anchor)
            y += size * leading
        return y

    def done(self):
        from PIL import Image
        return self.img.convert("RGBa").resize((self.w, self.h), Image.LANCZOS).convert("RGBA")


@lru_cache(maxsize=24)
def _background(top: tuple, bottom: tuple, glow: tuple, accent: tuple, dark: bool, motif: str):
    """A soft diagonal gradient, an ambient light and a faint geometric detail."""
    from PIL import Image, ImageDraw, ImageFilter
    small = Image.new("RGB", (2, 2))
    small.putdata([top, mix(top, bottom, 0.5), mix(top, bottom, 0.5), bottom])
    img = small.resize((W, H), Image.BICUBIC)

    light = Image.new("L", (W // 8, H // 8), 0)
    d = ImageDraw.Draw(light)
    d.ellipse([light.width * 0.58, -light.height * 0.55, light.width * 1.18, light.height * 0.55],
              fill=120 if dark else 34)
    light = light.filter(ImageFilter.GaussianBlur(28)).resize((W, H), Image.BICUBIC)
    img.paste(Image.new("RGB", (W, H), glow), (0, 0), light)

    detail = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(detail)
    faint = (255, 255, 255, 20) if dark else (*glow, 24)
    if motif == "rings":
        for n, r in enumerate((250, 390, 530, 670)):
            d.ellipse([W - 140 - r, H // 2 - r, W - 140 + r, H // 2 + r],
                      outline=(255, 255, 255, 30 - n * 5) if dark else (*glow, 36 - n * 6), width=2)
        d.ellipse([W - 400, H // 2 - 266, W - 380, H // 2 - 246], fill=(*accent, 230))
    else:
        for x in range(W - 430, W - 60, 34):
            for y in range(40, 330, 34):
                fade = max(0.0, 1 - math.hypot((W - 60 - x) / 380, (y - 40) / 300))
                if fade > 0:
                    d.ellipse([x, y, x + 4, y + 4], fill=(*faint[:3], int(faint[3] * 3 * fade)))
    return Image.alpha_composite(img.convert("RGBA"), detail).convert("RGB")


def background(theme: Theme, motif: str = "dots"):
    glow = theme.secondary
    return _background(theme.bg[0], theme.bg[1], glow, theme.accent, theme.dark, motif).copy()


def logo(theme: Theme, height: int = 62):
    """The company logo for this background: the uploaded one, else Minet's."""
    from PIL import Image, ImageOps
    own = BRAND_DIR / theme.brand["logo"] if theme.brand.get("logo") else None
    path = own if own and own.is_file() else ASSETS / ("logo-white.png" if theme.dark else "logo-colour.png")
    try:
        with Image.open(path) as source:
            mark = ImageOps.exif_transpose(source).convert("RGBA")
    except (OSError, ValueError):
        return None
    mark.thumbnail((300, height), Image.LANCZOS)
    if own and path == own and theme.dark:          # an unknown logo sits on a white plate
        plate = Art(mark.width + 28, mark.height + 20, theme.brand["font"])
        plate.rect([0, 0, plate.w, plate.h], fill=(255, 255, 255, 255), radius=12)
        art = plate.done()
        art.alpha_composite(mark, (14, 10))
        return art
    return mark


# ---------------------------------------------------------------------------
# icons: a small line set, drawn on a 24 x 24 grid
# ---------------------------------------------------------------------------

ICONS = ("shield", "document", "chart", "people", "phone", "search", "money", "gear", "clock",
         "link", "check", "bulb", "building", "alert")
ICON_WORDS = [
    ("alert", r"risk|fraud|loss|pain|friction|broken|threat|error|disput"),
    ("shield", r"protect|cover|insur|secur|safe|solven|trust"),
    ("money", r"premium|price|pricing|payout|pay|cost|capital|money|asset|float|invest|revenue|profit"),
    ("search", r"underwrit|assess|inspect|detect|screen|verify|research|analys"),
    ("document", r"polic|document|record|form|paper|compliance|contract|report"),
    ("people", r"customer|client|people|team|agent|broker|employee|user|learner|distribut"),
    ("phone", r"mobile|phone|digital|app\b|online|api|portal|whatsapp"),
    ("chart", r"data|ratio|growth|measure|metric|model|statist|performance"),
    ("gear", r"process|automat|operat|system|technolog|admin|servic"),
    ("clock", r"time|slow|fast|speed|renew|month|year|delay"),
    ("link", r"partner|connect|ecosystem|chain|integrat|relationship"),
    ("bulb", r"idea|innovat|insight|design|product|solution|learn"),
    ("building", r"organi[sz]ation|company|bank|insurer|reinsur|market|enterprise"),
]


def icon_for(text: str) -> str:
    lowered = text.lower()
    for name, pattern in ICON_WORDS:
        if re.search(rf"\b(?:{pattern})", lowered):
            return name
    return "check"


def draw_icon(art: Art, name: str, x: float, y: float, size: float, colour) -> None:
    """Draw an icon centred at (x, y)."""
    u = size / 24
    p = lambda px, py: (x + (px - 12) * u, y + (py - 12) * u)       # noqa: E731
    width = max(1.6, 1.9 * u)
    line = lambda *pts: art.line([p(*q) for q in pts], fill=colour, width=width)    # noqa: E731
    circle = lambda cx, cy, r: art.circle(*p(cx, cy), r * u, outline=colour, width=width)  # noqa: E731
    arc = lambda cx, cy, r, a, b: art.arc(*p(cx, cy), r * u, a, b, fill=colour, width=width)  # noqa: E731
    if name == "shield":
        line((12, 2.5), (20, 5.5), (20, 12), (12, 21.5), (4, 12), (4, 5.5), (12, 2.5))
        line((8.5, 12), (11, 14.5), (15.5, 9.5))
    elif name == "document":
        line((6, 2.5), (14, 2.5), (19, 7.5), (19, 21.5), (6, 21.5), (6, 2.5))
        line((14, 2.5), (14, 7.5), (19, 7.5))
        line((9, 13), (16, 13))
        line((9, 17), (16, 17))
    elif name == "chart":
        line((3.5, 3.5), (3.5, 20.5), (20.5, 20.5))
        line((8, 17), (8, 12))
        line((12.5, 17), (12.5, 7))
        line((17, 17), (17, 10))
    elif name == "people":
        circle(9, 8, 3.6)
        arc(9, 21, 7, 180, 360)
        circle(17, 9.5, 2.6)
        arc(17, 20, 5, 270, 360)
    elif name == "phone":
        art.rect([*p(6.5, 2.5), *p(17.5, 21.5)], outline=colour, width=width, radius=2.5 * u)
        line((10.5, 18), (13.5, 18))
    elif name == "search":
        circle(10.5, 10.5, 6.5)
        line((15.3, 15.3), (21, 21))
    elif name == "money":
        circle(12, 12, 9.5)
        line((15, 8.5), (10.5, 8.5), (9, 10.2), (10.5, 12), (13.5, 12), (15, 13.8), (13.5, 15.5), (9, 15.5))
        line((12, 6.5), (12, 17.5))
    elif name == "gear":
        circle(12, 12, 3.2)
        circle(12, 12, 7)
        for n in range(8):
            a = math.pi * n / 4
            line((12 + 7 * math.cos(a), 12 + 7 * math.sin(a)), (12 + 10 * math.cos(a), 12 + 10 * math.sin(a)))
    elif name == "clock":
        circle(12, 12, 9.5)
        line((12, 6.5), (12, 12), (16, 14))
    elif name == "link":
        art.rect([*p(2.5, 8.5), *p(13.5, 15.5)], outline=colour, width=width, radius=3.5 * u)
        art.rect([*p(10.5, 8.5), *p(21.5, 15.5)], outline=colour, width=width, radius=3.5 * u)
    elif name == "bulb":
        arc(12, 9.5, 6.5, 125, 415)
        line((8.3, 14.8), (9.5, 17.5), (14.5, 17.5), (15.7, 14.8))
        line((10, 21), (14, 21))
    elif name == "building":
        line((4, 21), (4, 4), (14, 4), (14, 21))
        line((14, 10), (20, 10), (20, 21))
        line((2.5, 21), (21.5, 21))
        for row in (8, 12, 16):
            line((7.5, row), (10.5, row))
    elif name == "alert":
        line((12, 3), (22, 20), (2, 20), (12, 3))
        line((12, 9.5), (12, 14))
        line((12, 17), (12, 17.2))
    else:
        circle(12, 12, 9.5)
        line((7.5, 12.2), (10.8, 15.5), (16.5, 9))
