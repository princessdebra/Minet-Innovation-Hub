"""Certificate rendering: the "digital" (dark) and "print" (white) designs.

Both follow the Minet certificate designs in Figma, on a 1200 x 848 page (A4 landscape).
Each is drawn once, as a picture at 300 dpi, which is what the screen preview shows, what
the PNG download is and what the PDF download holds, so the three can never differ.

If a signature picture is given it is signed above "Authorised by". Only its ink is used,
recoloured to suit the page, so a transparent PNG and a scan on white paper both work.
"""
from __future__ import annotations

import io
from functools import lru_cache
from pathlib import Path
from typing import Optional

ASSETS = Path(__file__).resolve().parent / "assets" / "certificate"
STYLES = ("digital", "print")
PAGE = (1200, 848)                      # design units
SCALE = 3508 / 1200                     # A4 landscape at 300 dpi

RED, INK, GREY, SOFT, WHITE = "#e21a22", "#222222", "#666666", "#d5d5d5", "#ffffff"
FONTS = {"regular": "TitilliumWeb-Regular.ttf", "semibold": "TitilliumWeb-SemiBold.ttf",
         "slab": "RobotoSlab.ttf"}

TYPE_LABEL = {
    "completion": "Certificate of completion",
    "assessed_competency": "Certificate of completion",      # worded the same for learners
}


def reportlab_available() -> bool:
    try:
        import reportlab  # noqa: F401
        return True
    except ImportError:
        return False


@lru_cache(maxsize=64)
def _font(face: str, size: int):
    from PIL import ImageFont
    font = ImageFont.truetype(str(ASSETS / FONTS[face]), size)
    if face == "slab":
        font.set_variation_by_axes([300])           # Roboto Slab Light
    return font


def learning_time(minutes: int) -> str:
    if not minutes or minutes <= 0:
        return ""
    if minutes < 60:
        return f"{minutes} minutes of learning"
    hours = round(minutes / 30) / 2
    return f"{hours:g} learning hour{'' if hours == 1 else 's'}"


class _Page:
    """Drawing in design units, with text placed the way the design places it."""

    def __init__(self, background: str):
        from PIL import Image, ImageDraw
        self.image = Image.new("RGB", (round(PAGE[0] * SCALE), round(PAGE[1] * SCALE)), background)
        self.draw = ImageDraw.Draw(self.image)

    def box(self, x, y, width, height, colour):
        self.draw.rectangle([round(x * SCALE), round(y * SCALE),
                             round((x + width) * SCALE) - 1, round((y + height) * SCALE) - 1],
                            fill=colour)

    def frame(self, x, y, width, height, colour):
        self.draw.rectangle([round(x * SCALE), round(y * SCALE),
                             round((x + width) * SCALE), round((y + height) * SCALE)],
                            outline=colour, width=max(1, round(SCALE)))

    def width(self, text: str, face: str, size: float, tracking: float = 0) -> float:
        return _font(face, round(size * SCALE)).getlength(text) / SCALE + tracking * max(0, len(text) - 1)

    def text(self, x, top, text, face, size, colour, *, align="left", leading=1.25, tracking=0.0):
        """`top` is the top of the line box; `x` is its left edge, centre or right edge."""
        font = _font(face, round(size * SCALE))
        ascent, descent = font.getmetrics()
        baseline = top * SCALE + (size * leading * SCALE - ascent - descent) / 2 + ascent
        total = self.width(text, face, size, tracking)
        left = x - (total / 2 if align == "center" else total if align == "right" else 0)
        if not tracking:
            self.draw.text((left * SCALE, baseline), text, font=font, fill=colour, anchor="ls")
            return
        for letter in text:
            self.draw.text((left * SCALE, baseline), letter, font=font, fill=colour, anchor="ls")
            left += font.getlength(letter) / SCALE + tracking

    def fit(self, text: str, face: str, size: float, room: float, smallest: float) -> float:
        """The largest size up to `size` at which the text fits on one line."""
        while size > smallest and self.width(text, face, size) > room:
            size -= 1
        return size

    def lines(self, text: str, face: str, size: float, room: float) -> list[str]:
        out: list[str] = []
        for word in text.split():
            if out and self.width(f"{out[-1]} {word}", face, size) <= room:
                out[-1] = f"{out[-1]} {word}"
            else:
                out.append(word)
        if len(out) > 2:                                    # never more than two lines
            second = out[1]
            while second and self.width(second + "…", face, size) > room:
                second = second[:-1]
            out = [out[0], second.rstrip() + "…"]
        return out

    def logo(self, x, y, name: str):
        from PIL import Image
        with Image.open(ASSETS / name) as source:
            mark = source.convert("RGBA").resize(
                (round(222 * SCALE), round(57.6 * SCALE)), Image.LANCZOS)
        self.image.paste(mark, (round(x * SCALE), round(y * SCALE)), mark)


def _signature(page: _Page, x, bottom, path, colour, height: float, width: float = 240):
    """Sign with the picture at `path`, its lower edge at `bottom`. Skipped if unreadable."""
    from PIL import Image, ImageOps
    try:
        with Image.open(path) as source:
            picture = ImageOps.exif_transpose(source).convert("RGBA")
    except (OSError, ValueError):
        return
    alpha = picture.getchannel("A")
    if alpha.getextrema()[0] > 250:                 # no transparency: the dark parts are the ink
        grey = ImageOps.autocontrast(picture.convert("L"), cutoff=1)
        alpha = grey.point(lambda v: 0 if v > 190 else min(255, (190 - v) * 3))
    bounds = alpha.point(lambda v: 255 if v > 30 else 0).getbbox()
    if not bounds:
        return
    ink = alpha.crop(bounds)
    scale = min(width * SCALE / ink.width, height * SCALE / ink.height)
    ink = ink.resize((max(1, round(ink.width * scale)), max(1, round(ink.height * scale))),
                     Image.LANCZOS)
    page.image.paste(colour, (round(x * SCALE), round(bottom * SCALE) - ink.height), ink)


def _course_title(page: _Page, x, top, title, size, colour, room, *, align, leading) -> float:
    """Draw the course title on one line, or two if it is very long. Returns the extra height."""
    fitted = page.fit(title, "semibold", size, room, size - 8)
    if page.width(title, "semibold", fitted) <= room:
        page.text(x, top, title, "semibold", fitted, colour, align=align, leading=leading)
        return 0
    lines = page.lines(title, "semibold", size - 8, room)
    for number, line in enumerate(lines):
        page.text(x, top + number * (size - 8) * leading, line, "semibold", size - 8, colour,
                  align=align, leading=leading)
    return (len(lines) - 1) * (size - 8) * leading


def _details(page: _Page, columns: tuple, base: float, d: dict, label: str, value: str,
             size: float, leading: float, label_gap: float, value_gap: float):
    left, middle, right = columns
    for x, align, heading, text in ((left, "left", "COMPLETION DATE", d["issued_on"]),
                                    (middle, "left", "AUTHORISED BY", d["authority"]),
                                    (right, "right", "CREDENTIAL ID", d["number"])):
        page.text(x, base + label_gap, heading, "semibold", 11, label, align=align, leading=leading)
        page.text(x, base + value_gap, text, "regular", size, value, align=align, leading=leading)


def _digital(d: dict) -> _Page:
    page = _Page(INK)
    rule = "#555555"
    page.box(0, 0, 1200, 8, RED)
    page.frame(24, 24, 1152, 800, rule)
    page.logo(64, 54, "logo-white.png")
    page.text(64, 123, "KENYA  •  INNOVATION HUB", "regular", 12, SOFT)
    page.text(1136, 64, "MINET INNOVATION", "regular", 14, WHITE, align="right")
    page.text(1136, 81.5, "LEARNING ACADEMY", "regular", 14, WHITE, align="right")
    page.box(64, 148, 1072, 1, rule)

    centre = 600
    page.text(centre, 206, d["heading"].upper(), "semibold", 16, WHITE, align="center", tracking=3)
    page.text(centre, 254, "This certificate is proudly presented to", "regular", 18, SOFT, align="center")
    size = page.fit(d["name"], "slab", 64, 1040, 30)
    page.text(centre, 299 + (64 - size) * 0.6, d["name"], "slab", size, WHITE, align="center")
    page.box(400, 391, 400, 1, rule)
    page.text(centre, 419, "for successfully completing the course", "regular", 18, SOFT, align="center")
    extra = _course_title(page, centre, 456, d["course"], 34, WHITE, 1040, align="center", leading=1.25)
    page.text(centre, 512 + extra, d["standard"], "regular", 16, SOFT, align="center")

    if d["signature"]:
        _signature(page, 434, 608, d["signature"], WHITE, 44)
    page.box(64, 612, 1072, 1, rule)
    _details(page, (64, 434, 1136), 612, d, SOFT, WHITE, 18, 1.25, 26, 50)
    page.text(centre, 725, f"Verify this achievement at {d['verify']}", "regular", 13, SOFT, align="center")
    return page


def _print(d: dict) -> _Page:
    page = _Page(WHITE)
    page.box(0, 0, 1200, 12, RED)
    page.text(68, 64, "MINET INNOVATION LEARNING ACADEMY", "semibold", 12, GREY, leading=1.15)
    first, _, rest = d["heading"].partition(" of ")
    page.text(68, 106, f"{first} of", "slab", 56, RED, leading=1.15)
    page.text(68, 170.4, rest, "slab", 56, RED, leading=1.15)
    page.logo(910, 56, "logo-colour.png")
    page.text(1132, 126, "KENYA  •  INNOVATION HUB", "regular", 12, GREY, align="right", leading=1.15)
    page.box(68, 263, 80, 4, RED)

    page.text(68, 302, "THIS CERTIFICATE IS PROUDLY PRESENTED TO", "semibold", 12, GREY, leading=1.15)
    size = page.fit(d["name"], "slab", 60, 1064, 30)
    page.text(68, 334 + (60 - size) * 0.6, d["name"], "slab", size, INK, leading=1.15)
    page.text(68, 428, "for successfully completing the course", "regular", 18, GREY, leading=1.15)
    extra = _course_title(page, 68, 466, d["course"], 32, RED, 1064, align="left", leading=1.15)
    page.text(68, 524 + extra, d["standard"], "regular", 16, GREY, leading=1.15)

    if d["signature"]:
        _signature(page, 428, 645, d["signature"], INK, 64)
    page.box(68, 650, 1064, 1, "#dddddd")
    _details(page, (68, 428, 1132), 650, d, GREY, INK, 17, 1.15, 24, 48)
    page.text(68, 752, f"Verify at {d['verify']}", "regular", 12, GREY, leading=1.15)
    return page


def _picture(*, style: str, recipient_name: str, course_title: str, certificate_number: str,
             verification_url: str, issued_on: str, certificate_type: str = "completion",
             organisation: str = "Minet", authority: str = "Minet Kenya Innovation Hub",
             minutes: int = 0, pass_percent: Optional[int] = None,
             signature: Optional[Path] = None):
    standard = [learning_time(minutes),
                f"Final assessment: {pass_percent}% minimum" if pass_percent else ""]
    details = {
        "heading": TYPE_LABEL.get(certificate_type, TYPE_LABEL["completion"]),
        "name": " ".join(recipient_name.split()),
        "course": " ".join(course_title.split()),
        "number": certificate_number,
        "verify": verification_url,
        "issued_on": issued_on,
        "authority": authority,
        "standard": "  /  ".join(part for part in standard if part),
        "signature": signature,
    }
    return (_print if style == "print" else _digital)(details).image


def render_certificate_png(**details) -> bytes:
    buffer = io.BytesIO()
    _picture(**details).save(buffer, "PNG", dpi=(300, 300))
    return buffer.getvalue()


def render_certificate_pdf(**details) -> bytes:
    """A single landscape A4 page. Raises RuntimeError if reportlab is absent."""
    try:
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.utils import ImageReader
        from reportlab.pdfgen import canvas
    except ImportError as exc:  # pragma: no cover - guarded by the route
        raise RuntimeError(
            "PDF certificates need reportlab. Install it with: pip install reportlab"
        ) from exc

    buffer = io.BytesIO()
    width, height = landscape(A4)
    pdf = canvas.Canvas(buffer, pagesize=landscape(A4))
    pdf.setTitle(f"{details['course_title']} - {details['recipient_name']}")
    pdf.setAuthor(details.get("organisation", "Minet"))
    pdf.setSubject(TYPE_LABEL.get(details.get("certificate_type"), "Certificate"))
    pdf.drawImage(ImageReader(_picture(**details)), 0, 0, width, height)
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()
