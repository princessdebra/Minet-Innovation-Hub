"""Make the narrated explainer video for Course 5, lesson 1.

    python -m courses.make_p05_video                  make the video
    python -m courses.make_p05_video --preview        only draw the slides (no voice needed)
    python -m courses.make_p05_video --samples        short samples of the available voices

Needs the narration voice (Kokoro) to be running, see voice/README.md, and FFmpeg.
Writes into courses/media/p05/:
  lesson-1-explainer.mp4       1080p, narrated, captions inside
  lesson-1-explainer.vtt       captions (the platform shows these as a switchable track)
  lesson-1-explainer.chapters.json
  lesson-1-explainer-poster.png

The voice comes from P05_VOICE (default bm_george) and KOKORO_URL. Any voice server that answers
POST {KOKORO_URL}/audio/speech with a WAV works, so a different voice can be used without
touching the pictures or the timing.

How it is built: every slide is drawn in a few steps, so a point appears when the narrator reaches it.
The narration is recorded one sentence at a time, so the steps are timed from the real length of each
sentence. Slides dissolve into each other. The sound is levelled to broadcast loudness.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import httpx
import numpy as np
from PIL import Image, ImageDraw

from courses import p05_video_script as script
from tools import make_course_video as video

HERE = Path(__file__).resolve().parent
MEDIA = HERE / "media" / "p05"
LOGO = HERE.parents[1] / "frontend" / "src" / "assets" / "minet-logo.png"
CACHE = Path(os.getenv("P05_VIDEO_CACHE") or (Path(tempfile.gettempdir()) / "minet-p05-video"))   # working files, safe to delete
NAME = "lesson-1-explainer"

W, H, FPS = 1920, 1080, 24
INK, RED, GREY = (15, 23, 42), (226, 26, 34), (100, 116, 139)
LINE, PALE, WHITE = (203, 213, 225), (241, 245, 249), (255, 255, 255)
SLATE, STEEL, SKY = (51, 65, 85), (71, 85, 105), (148, 163, 184)
RED_TINT, RED_LINE, FAINT = (253, 236, 237), (244, 170, 174), (170, 182, 198)
MX = 96                       # side margin

# Timing, in seconds
TITLE_CARD, END_CARD = 4.0, 5.0
LEAD, GAP, TAIL = 0.45, 0.30, 0.80
FADE_STEP, FADE_SLIDE = 0.35, 0.70
SPEED = 0.97


# ============================================================ drawing helpers
def F(weight: str, size: int):
    return video.font(weight, size)


def wrap(d, text: str, font, width: int) -> list[str]:
    words, lines, line = text.split(), [], ""
    for word in words:
        trial = f"{line} {word}".strip()
        if d.textlength(trial, font=font) <= width or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    return lines + ([line] if line else [])


def put(d, x, y, text, weight, size, fill, width=None, lh=1.28, anchor="l") -> int:
    """Draw text, wrapped to `width`. Returns the y below the last line."""
    font = F(weight, size)
    for line in (wrap(d, text, font, width) if width else [text]):
        w = d.textlength(line, font=font)
        px = x - w / 2 if anchor == "c" else x - w if anchor == "r" else x
        d.text((px, y), line, font=font, fill=fill)
        y += int(size * lh)
    return y


def box(d, xy, fill=PALE, outline=LINE, radius=18, width=2):
    d.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=width)


def disc(d, cx, cy, r, fill, label=None, ink=WHITE, size=None):
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=fill)
    if label is not None:
        s = size or int(r * 1.15)
        put(d, cx, cy - int(s * 0.62), str(label), "Bold", s, ink, anchor="c")


def pill(d, x, y, label, fill, ink=WHITE, size=24, outline=None) -> int:
    w = int(d.textlength(label, font=F("SemiBold", size))) + 40
    h = size + 22
    d.rounded_rectangle((x, y, x + w, y + h), radius=h // 2, fill=fill, outline=outline, width=2)
    put(d, x + 20, y + 10, label, "SemiBold", size, ink)
    return w


def arrow(d, x1, y1, x2, y2, colour=GREY, width=6):
    d.line((x1, y1, x2, y2), fill=colour, width=width)
    a = math.atan2(y2 - y1, x2 - x1)
    for side in (-1, 1):
        b = a + math.pi + side * 0.5
        d.line((x2, y2, x2 + 26 * math.cos(b), y2 + 26 * math.sin(b)), fill=colour, width=width)


_logo_cache: dict = {}


def logo(height=52):
    if height not in _logo_cache:
        im = Image.open(LOGO).convert("RGBA")
        _logo_cache[height] = im.resize((int(im.width * height / im.height), height), Image.LANCZOS)
    return _logo_cache[height]


def chrome(slide: dict, number: int, total: int):
    """The frame every slide shares: tracker, headline, rule, source line and page number."""
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, 10), fill=RED)
    put(d, MX, 40, slide["tracker"].upper(), "SemiBold", 22, RED)
    y = put(d, MX, 78, slide["title"], "Bold", 52, INK, width=1480, lh=1.18)
    d.line((MX, y + 12, W - MX, y + 12), fill=LINE, width=2)
    lg = logo(50)
    img.paste(lg, (W - MX - lg.width, 40), lg)
    d.line((MX, H - 70, W - MX, H - 70), fill=LINE, width=1)
    put(d, MX, H - 52, slide["source"], "Regular", 20, GREY, width=1560)
    put(d, W - MX, H - 52, f"{number}", "SemiBold", 20, GREY, anchor="r")
    return img, d, y + 38


# ============================================================ the slides
def slide_hook(state: int, c):
    img, d, top = c
    if state >= 1:
        box(d, (MX, top + 4, W - MX, top + 118), fill=PALE)
        d.rectangle((MX, top + 4, MX + 10, top + 118), fill=RED)
        put(d, MX + 40, top + 18, "THE REQUEST", "SemiBold", 20, RED)
        put(d, MX + 40, top + 52, "A client wants to change the address on their policy.", "SemiBold", 36, INK)
    steps = ["Print the form", "Sign it", "Scan it", "Email it"]
    if state >= 2:
        y = top + 170
        put(d, MX, y - 8, "TODAY", "SemiBold", 22, GREY)
        cw, gap = 360, 72
        x0 = MX + (1728 - (4 * cw + 3 * gap)) // 2
        for i, label in enumerate(steps):
            x = x0 + i * (cw + gap)
            box(d, (x, y + 30, x + cw, y + 150), fill=WHITE, outline=LINE)
            disc(d, x + 50, y + 90, 24, SLATE, i + 1)
            put(d, x + 92, y + 70, label, "SemiBold", 32, INK, width=cw - 110)
            if i < 3:
                arrow(d, x + cw + 10, y + 90, x + cw + gap - 10, y + 90)
    if state >= 3:
        y = top + 380
        put(d, MX, y - 8, "WITH THE FORM AS A PDF ON OUR WEBSITE", "SemiBold", 22, GREY)
        cw, gap = 300, 57
        labels = ["Download the PDF"] + steps
        for i, label in enumerate(labels):
            x = MX + i * (cw + gap)
            new = i == 0
            box(d, (x, y + 30, x + cw, y + 150), fill=RED_TINT if new else WHITE, outline=RED if new else LINE,
                width=3 if new else 2)
            if new:
                pill(d, x + cw - 92, y + 40, "NEW", RED, size=16)
                put(d, x + 22, y + 66, label, "SemiBold", 30, INK, width=cw - 130)
            else:
                put(d, x + 22, y + 66, label, "SemiBold", 30, GREY, width=cw - 40)
            if i < 4:
                arrow(d, x + cw + 8, y + 90, x + cw + gap - 8, y + 90, FAINT)
    if state >= 4:
        box(d, (MX, top + 590, 1296, top + 740), fill=INK, outline=INK)
        put(d, MX + 50, top + 636, "Is this digital transformation?", "Bold", 52, WHITE, width=1100)
    if state >= 5:
        box(d, (1330, top + 590, W - MX, top + 740), fill=RED, outline=RED)
        put(d, 1330 + 40, top + 612, "Not yet.", "Bold", 60, WHITE)
        put(d, 1330 + 40, top + 690, "A useful first step. Only the start.", "Regular", 24, WHITE, width=440)


def slide_steps(state: int, c):
    img, d, top = c
    cw, gap, base = 540, 54, H - 100
    heights = [470, 560, 650]
    names = ["Digitisation", "Digitalisation", "Digital transformation"]
    colours = [SKY, STEEL, RED]
    ghost = ["Paper becomes files", "A process works better", "The business itself changes"]
    changes = ["Paper becomes digital files. The work itself does not change.",
               "A digital tool improves a process. The business stays the same.",
               "The offer, the way we earn and the client experience all change."]
    examples = ["Example: scan a claim form into a PDF.",
                "Example: claims arrive through a portal and are sent to the right person.",
                "Illustrative example: cover that switches on only for the time it is needed."]
    for i in range(3):
        x = MX + i * (cw + gap)
        topy = base - heights[i]
        shown = state >= i + 1
        box(d, (x, topy, x + cw, base), fill=PALE if shown else WHITE, outline=LINE)
        d.rounded_rectangle((x, topy, x + cw, topy + 100), radius=18, fill=colours[i] if shown else LINE)
        d.rectangle((x, topy + 60, x + cw, topy + 100), fill=colours[i] if shown else LINE)
        disc(d, x + 52, topy + 50, 28, WHITE, i + 1, ink=colours[i] if shown else GREY)
        put(d, x + 96, topy + 28, names[i], "Bold", 34, WHITE if shown else GREY, width=cw - 110, lh=1.1)
        if shown:
            put(d, x + 30, topy + 130, "WHAT CHANGES", "SemiBold", 20, RED)
            yy = put(d, x + 30, topy + 160, changes[i], "SemiBold", 30, INK, width=cw - 60)
            put(d, x + 30, yy + 16, examples[i], "Regular", 26, GREY, width=cw - 60)
        else:
            put(d, x + 30, topy + 130, ghost[i], "Regular", 28, FAINT, width=cw - 60)
    if state >= 4:
        x2 = MX + 2 * cw + gap
        d.line((MX, top + 22, x2 - gap // 2 - 4, top + 22), fill=RED, width=6)
        d.line((MX, top + 22, MX, top + 46), fill=RED, width=6)
        d.line((x2 - gap // 2 - 4, top + 22, x2 - gap // 2 - 4, top + 46), fill=RED, width=6)
        put(d, MX, top + 62, "Many organisations stop here", "Bold", 40, RED)
        put(d, MX, top + 118, "Buying technology feels like progress, but it is only one ingredient.", "Regular", 28, SLATE,
            width=1000)


TYPES = {
    "Configuration": [("Profit model", "How do we make money?"), ("Network", "Who do we work with?"),
                      ("Structure", "How do we organise our people and assets?"), ("Process", "How do we do the work?")],
    "Offering": [("Product performance", "What does the product do?"), ("Product system", "What goes well with it?")],
    "Experience": [("Service", "How do we support the client?"), ("Channel", "How do clients reach us?"),
                   ("Brand", "How do we show who we are?"), ("Customer engagement", "How do clients deal with us over time?")],
}


def slide_types(state: int, c):
    img, d, top = c
    panels = [("Configuration", "How the business is set up", MX, 700), ("Offering", "What we sell", MX + 720, 360),
              ("Experience", "How clients feel it", MX + 1100, 628)]
    bottom = H - 100
    money = {"Profit model", "Network", "Service", "Channel", "Brand", "Customer engagement"}
    n = 0
    for name, sub, x, w in panels:
        box(d, (x, top, x + w, bottom), fill=PALE, outline=LINE, radius=20)
        put(d, x + 26, top + 18, name, "Bold", 34, INK)
        put(d, x + 26, top + 62, sub, "Regular", 24, GREY)
        cards = TYPES[name]
        cols = 1 if name == "Offering" else 2
        rows = math.ceil(len(cards) / cols)
        cw = (w - 26 * (cols + 1)) / cols
        ch = (bottom - top - 118 - 26 * rows) / rows
        for i, (label, question) in enumerate(cards):
            n += 1
            cx = x + 26 + (i % cols) * (cw + 26)
            cy = top + 118 + (i // cols) * (ch + 26)
            product = label == "Product performance"
            if state >= 3:
                style = "red" if product else "ink" if label in money else "dim"
            elif state == 2:
                style = "red" if product else "dim"
            else:
                style = "plain"
            fill = {"red": RED_TINT, "ink": WHITE, "dim": WHITE, "plain": WHITE}[style]
            edge = {"red": RED, "ink": INK, "dim": LINE, "plain": LINE}[style]
            txt = FAINT if style == "dim" else INK
            sub_c = FAINT if style == "dim" else SLATE
            box(d, (cx, cy, cx + cw, cy + ch), fill=fill, outline=edge, width=3 if style in ("red", "ink") else 2, radius=14)
            disc(d, cx + 40, cy + 44, 22, RED if style == "red" else FAINT if style == "dim" else INK, n, size=24)
            yy = put(d, cx + 76, cy + 22, label, "Bold", 28, txt, width=cw - 96, lh=1.15)
            put(d, cx + 24, max(yy, cy + 78) + 10, question, "Regular", 24, sub_c, width=cw - 48, lh=1.25)


def slide_mpesa(state: int, c):
    img, d, top = c
    if state >= 1:
        x = MX
        for label in ("Kenya, March 2007", "Safaricom with Vodafone", "Worked on basic phones"):
            x += pill(d, x, top - 12, label, WHITE, ink=SLATE, size=22, outline=LINE) + 16
    cw, gap = 399, 44
    cy, ch = top + 56, 290
    cards = [("Cash in", "A person gives cash to a local agent, who adds it to their phone account.", {3}),
             ("On the phone", "The amount shows on the phone, ready to use. A bank account is not needed.", {1}),
             ("Send", "They pick a person and an amount from a menu on the SIM card.", {1}),
             ("Cash out", "The person who receives it shows their phone to an agent and takes cash.", {3})]
    tags = ["Network and channel: agents", "Product performance", "Service: a simple menu", "Network and channel: agents"]
    for i, (title, body, lit) in enumerate(cards):
        x = MX + i * (cw + gap)
        on = state >= min(lit) and (state >= 2 if i in (0, 3) else state >= 1)
        hi = (i in (1, 2) and state >= 1) or (i in (0, 3) and state >= 2)
        box(d, (x, cy, x + cw, cy + ch), fill=PALE, outline=RED if hi else LINE, width=3 if hi else 2)
        d.rounded_rectangle((x, cy, x + cw, cy + 82), radius=18, fill=SLATE if i % 2 == 0 else STEEL)
        d.rectangle((x, cy + 50, x + cw, cy + 82), fill=SLATE if i % 2 == 0 else STEEL)
        disc(d, x + 44, cy + 41, 24, WHITE, i + 1, ink=SLATE, size=26)
        put(d, x + 84, cy + 22, title, "Bold", 32, WHITE)
        put(d, x + 26, cy + 106, body, "Regular", 26, SLATE, width=cw - 52)
        if hi:
            pill(d, x + 6, cy + ch + 22, tags[i], RED if "Network" in tags[i] else INK, size=21)
        if i < 3:
            arrow(d, x + cw + 6, cy + ch // 2, x + cw + gap - 6, cy + ch // 2, GREY, 5)
    if state >= 3:
        box(d, (MX, cy + ch + 96, W - MX, cy + ch + 176), fill=PALE, outline=RED if state >= 3 else LINE, width=3)
        put(d, MX + 40, cy + ch + 116, "Small fees on transactions paid for the service", "SemiBold", 34, INK)
        pill(d, W - MX - 40 - 200, cy + ch + 112, "Profit model", INK, size=21)
    if state >= 4:
        y = cy + ch + 206
        box(d, (MX, y, W - MX, y + 150), fill=INK, outline=INK)
        put(d, MX + 50, y + 8, "5", "Bold", 118, RED)
        put(d, MX + 140, y + 30, "of the ten types of innovation at work together", "Bold", 36, WHITE)
        x = MX + 140
        for label in ("Product performance", "Network", "Channel", "Service", "Profit model"):
            x += pill(d, x, y + 88, label, SLATE, size=20) + 10


def slide_horizons(state: int, c):
    img, d, top = c
    if state >= 6:
        w = int(d.textlength("A guide, not a rule", font=F("SemiBold", 22))) + 40
        pill(d, W - MX - w, top - 12, "A guide, not a rule", WHITE, ink=RED, size=22, outline=RED)
    cw, gap, y0, y1 = 560, 24, top + 40, top + 560
    items = [("Horizon 1", "Core", "Improve today's business for today's clients.", 70, 10, SLATE),
             ("Horizon 2", "Adjacent", "Build something new next to the core: new clients or new offers.", 20, 20, STEEL),
             ("Horizon 3", "Transformational", "Explore bold bets on new markets or new needs.", 10, 70, RED)]
    for i, (hz, name, desc, share, ret, colour) in enumerate(items):
        if state < 1:
            break
        x = MX + i * (cw + gap)
        box(d, (x, y0, x + cw, y1), fill=PALE, outline=LINE, radius=20)
        put(d, x + 30, y0 + 24, hz.upper(), "SemiBold", 22, RED)
        put(d, x + 30, y0 + 58, name, "Bold", 44, INK)
        if state >= 2 + i:
            put(d, x + 30, y0 + 122, desc, "Regular", 27, SLATE, width=cw - 60)
        if state >= 5:
            r = 18 + 112 * math.sqrt(share / 70)
            cx, cy = x + cw // 2, y0 + 360
            disc(d, cx, cy, int(r), colour)
            put(d, cx, cy - (34 if share > 10 else 22), f"{share}%", "Bold", 64 if share > 10 else 44, WHITE, anchor="c")
            if share > 10:
                put(d, cx, cy + 22, "of effort", "SemiBold", 24, WHITE, anchor="c")
            else:
                put(d, cx, cy + int(r) + 6, "of effort", "SemiBold", 22, GREY, anchor="c")
    if state >= 7:
        box(d, (MX, y1 + 26, W - MX, y1 + 130), fill=INK, outline=INK)
        put(d, MX + 40, y1 + 40, "Share of long-term returns in the same study", "SemiBold", 24, SKY)
        xs = [MX + 40, MX + 40 + 560 + 24, MX + 40 + 2 * (560 + 24)]
        for x, (label, val) in zip(xs, [("Core", "about 10%"), ("Adjacent", "about 20%"), ("Transformational", "about 70%")]):
            put(d, x, y1 + 78, f"{label}  {val}", "Bold", 34, RED if label == "Transformational" else WHITE)


GROUPS = [("Innovators", 2.5), ("Early adopters", 13.5), ("Early majority", 34), ("Late majority", 34), ("Laggards", 16)]


def slide_adoption(state: int, c):
    img, d, top = c
    left, right, base, peak = MX + 10, W - MX - 10, H - 300, top + 175
    bounds = [-3.0, -2.0, -1.0, 0.0, 1.0, 3.0]

    def px(z):
        return left + (z + 3) / 6 * (right - left)

    def py(z):
        return base - (base - peak) * math.exp(-z * z / 2)
    for i, ((name, pct), z0, z1) in enumerate(zip(GROUPS, bounds, bounds[1:])):
        colour = SKY
        if state >= 1 and i in (0, 1):
            colour = STEEL if state == 1 else (115, 130, 150)
        if state >= 2 and i in (2, 3):
            colour = SLATE
        pts = [(px(z0), base)] + [(px(z0 + (z1 - z0) * k / 50), py(z0 + (z1 - z0) * k / 50)) for k in range(51)] + [(px(z1), base)]
        d.polygon(pts, fill=colour, outline=WHITE)
        mid = (px(z0) + px(z1)) / 2
        hot = (state >= 1 and i in (0, 1)) or (state >= 2 and i in (2, 3))
        put(d, mid, base + 18, name, "SemiBold", 27, INK if hot else GREY, anchor="c")
        put(d, mid, base + 58, f"{pct:g}%", "Bold", 36, RED if i == 1 and state >= 1 else (INK if hot else GREY), anchor="c")
    if state >= 3:
        gx = px(-1.0)
        for yy in range(top + 150, base, 22):
            d.line((gx, yy, gx, yy + 12), fill=RED, width=5)
        box(d, (gx - 340, top + 20, gx + 340, top + 90), fill=WHITE, outline=RED, width=3, radius=14)
        put(d, gx, top + 34, "The chasm", "Bold", 36, RED, anchor="c")
        put(d, gx, top + 98, "Keen early users are not enough for the mainstream.", "Regular", 24, SLATE, anchor="c")
    if state >= 4:
        box(d, (MX, H - 175, W - MX, H - 95), fill=INK, outline=INK)
        put(d, W // 2, H - 156, "Involve the people who will use the idea from the start", "Bold", 36, WHITE, anchor="c")


def slide_barriers(state: int, c):
    img, d, top = c
    cw, gap = 560, 24
    cy, ch = top + 6, 310
    cards = [("Legacy debt", "Old systems and quick fixes make every change slow and costly."),
             ("Separate goals", "Teams are measured on their own targets. Nobody owns the whole client journey."),
             ("Fear of risk", "Waiting feels safer than trying something new.")]
    for i, (title, body) in enumerate(cards):
        x = MX + i * (cw + gap)
        shown = state >= i + 1
        box(d, (x, cy, x + cw, cy + ch), fill=PALE if shown else WHITE, outline=LINE)
        disc(d, x + 46, cy + 52, 28, RED if shown else LINE, i + 1, ink=WHITE if shown else GREY)
        put(d, x + 92, cy + 32, title, "Bold", 40, INK if shown else FAINT)
        if shown:
            put(d, x + 30, cy + 120, body, "Regular", 30, SLATE, width=cw - 60)
    if state >= 4:
        box(d, (MX, cy + ch + 34, W - MX, cy + ch + 124), fill=WHITE, outline=INK, width=3)
        put(d, MX + 40, cy + ch + 56, "The answer is not a giant project.", "Bold", 40, INK)
    if state >= 5:
        y = cy + ch + 160
        put(d, MX, y - 4, "SMALL, QUICK EXPERIMENTS", "SemiBold", 22, RED)
        labels = ["One question", "A few people", "A few weeks", "Decide: carry on, change or stop"]
        widths = [330, 340, 340, 640]
        x = MX
        for i, (label, w) in enumerate(zip(labels, widths)):
            box(d, (x, y + 32, x + w, y + 136), fill=RED if i == 3 else SLATE, outline=RED if i == 3 else SLATE, radius=16)
            put(d, x + w // 2, y + 56, label, "Bold", 32, WHITE, anchor="c", width=w - 40)
            if i < 3:
                arrow(d, x + w + 6, y + 84, x + w + 52 - 6, y + 84, GREY)
            x += w + 52


def slide_close(state: int, c):
    img, d, top = c
    box(d, (MX, top + 4, W - MX, top + 130), fill=PALE)
    d.rectangle((MX, top + 4, MX + 10, top + 130), fill=RED)
    put(d, MX + 44, top + 40, "A PDF online is a step, not transformation.", "Bold", 48, INK)
    qs = [("What changes for the client, the process and the business?", "Digitise, digitalise or transform?"),
          ("Which of the ten types could we add?", "Look beyond the product."),
          ("What small test could we run first?", "One question, a few people, a few weeks.")]
    cw, gap = 560, 24
    y = top + 176
    for i, (q, helper) in enumerate(qs):
        if state < i + 1:
            continue
        x = MX + i * (cw + gap)
        box(d, (x, y, x + cw, y + 470), fill=WHITE, outline=LINE)
        d.rounded_rectangle((x, y, x + cw, y + 14), radius=7, fill=RED)
        disc(d, x + 60, y + 90, 40, INK, i + 1, size=44)
        yy = put(d, x + 34, y + 160, q, "Bold", 38, INK, width=cw - 68, lh=1.22)
        put(d, x + 34, yy + 16, helper, "Regular", 28, GREY, width=cw - 68)


DRAW = {"hook": slide_hook, "steps": slide_steps, "types": slide_types, "mpesa": slide_mpesa,
        "horizons": slide_horizons, "adoption": slide_adoption, "barriers": slide_barriers, "close": slide_close}


def title_card():
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, 14), fill=RED)
    lg = logo(96)
    img.paste(lg, (MX + 24, 120), lg)
    put(d, MX + 24, 330, "MINET INNOVATION ACADEMY  |  DIGITAL  |  EXPLORER", "SemiBold", 26, RED)
    y = put(d, MX + 24, 392, script.LESSON, "Bold", 84, INK, width=1500, lh=1.12)
    d.rectangle((MX + 24, y + 22, MX + 24 + 110, y + 28), fill=RED)
    put(d, MX + 24, y + 62, script.COURSE, "Regular", 40, GREY)
    put(d, MX + 24, H - 130, "Lesson 1 of 6  |  Video", "Regular", 26, GREY)
    return img


def end_card():
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, 14), fill=RED)
    lg = logo(70)
    img.paste(lg, (MX + 24, 110), lg)
    put(d, MX + 24, 300, "NEXT", "SemiBold", 26, RED)
    put(d, MX + 24, 346, "Digital innovation in ten slides", "Bold", 76, INK, width=1500, lh=1.12)
    put(d, MX + 24, 520, "Then three real cases, a worksheet to try on your own idea, and a short quiz.", "Regular", 36, GREY, width=1400)
    y = 700
    for i, label in enumerate(["What changes?", "Which types?", "What small test?"]):
        x = MX + 24 + i * 420
        box(d, (x, y, x + 390, y + 100), fill=PALE)
        disc(d, x + 50, y + 50, 26, RED, i + 1, size=28)
        put(d, x + 92, y + 30, label, "SemiBold", 30, INK)
    return img


# ============================================================ the voice
def clean_for_voice(text: str) -> str:
    """Spell out what a speech engine may misread."""
    return text.replace("M-Pesa", "M Pesa")


def speak(text: str, voice: str, url: str) -> tuple[np.ndarray, int]:
    key = hashlib.sha256(f"{voice}|{SPEED}|{url.split('//')[-1].split('/')[0]}|{text}".encode()).hexdigest()[:24]
    path = CACHE / f"{key}.wav"
    if not path.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        r = httpx.post(f"{url.rstrip('/')}/audio/speech", timeout=120, json={
            "model": "kokoro-v1", "input": clean_for_voice(text), "voice": voice, "speed": SPEED, "response_format": "wav"})
        r.raise_for_status()
        path.write_bytes(r.content)
    with wave.open(str(path), "rb") as w:
        rate, n = w.getframerate(), w.getnframes()
        data = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float32) / 32768.0
        if w.getnchannels() > 1:
            data = data.reshape(-1, w.getnchannels()).mean(axis=1)
    return trim(data, rate), rate


def trim(x: np.ndarray, rate: int) -> np.ndarray:
    """Cut the silence the voice leaves at both ends, keeping a breath."""
    keep = int(0.04 * rate)
    loud = np.where(np.abs(x) > 0.004)[0]
    if not len(loud):
        return x
    return x[max(0, loud[0] - keep): loud[-1] + keep]


# ============================================================ timeline
def build_timeline(voice: str, url: str):
    """Record every sentence, then work out when everything happens."""
    audio, rate, t = [], 24000, 0.0
    parts: list[np.ndarray] = []

    def silence(seconds):
        nonlocal t
        parts.append(np.zeros(int(seconds * rate), dtype=np.float32))
        t += seconds

    events = [{"t": 0.0, "kind": "title"}]
    cues, chapters = [], []
    silence(TITLE_CARD)
    total = len(script.SLIDES)
    for si, slide in enumerate(script.SLIDES):
        silence(LEAD)
        chapters.append({"title": slide["tracker"], "start": round(t, 2)})
        starts = []
        n_initial = sum(1 for b in slide["builds"] if b == 0)
        events.append({"t": t - LEAD, "kind": "state", "slide": si, "state": n_initial, "fade": FADE_SLIDE})
        for k, sentence in enumerate(slide["sentences"]):
            samples, rate_k = speak(sentence, voice, url)
            rate = rate_k
            starts.append(t)
            cues.append({"start": t, "end": t + len(samples) / rate, "text": sentence})
            parts.append(samples.astype(np.float32))
            t += len(samples) / rate
            for s, b in enumerate(slide["builds"], start=1):
                if b == k + 1:       # this build appears at the start of the next sentence
                    pass
            silence(GAP)
        # builds appear when their sentence starts
        for s, b in enumerate(slide["builds"], start=1):
            if b > 0:
                events.append({"t": starts[b] - 0.05, "kind": "state", "slide": si, "state": s, "fade": FADE_STEP})
        silence(TAIL)
    events.append({"t": t, "kind": "end", "fade": FADE_SLIDE})
    silence(END_CARD)
    narration = np.concatenate(parts)
    events.sort(key=lambda e: e["t"])
    return narration, rate, events, cues, chapters, t


def vtt_time(x: float) -> str:
    h, rem = divmod(x, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{s:06.3f}"


def balanced(text: str, limit: int = 46) -> str:
    """One line if it is short, otherwise two lines of about the same length (no lonely last word)."""
    if len(text) <= limit:
        return text
    words = text.split()
    best, size = 1, None
    for i in range(1, len(words)):
        left, right = len(" ".join(words[:i])), len(" ".join(words[i:]))
        if size is None or abs(left - right) < size:
            best, size = i, abs(left - right)
    return " ".join(words[:best]) + "\n" + " ".join(words[best:])


def captions(cues: list[dict], vtt: bool) -> str:
    """Cues of at most two short lines; a long sentence is split at a comma or the middle."""
    out = []
    for cue in cues:
        text, start, end = cue["text"], cue["start"], cue["end"]
        pieces = [text]
        if len(text) > 86:
            words = text.split()
            mid = len(text) / 2
            best, run = 0, 0
            for i, w in enumerate(words):
                run += len(w) + 1
                if abs(run - mid) < abs(sum(len(x) + 1 for x in words[:best]) - mid):
                    best = i + 1
            pieces = [" ".join(words[:best]), " ".join(words[best:])]
        total = sum(len(p) for p in pieces)
        at = start
        for p in pieces:
            span = (end - start) * len(p) / total
            out.append((at, at + span, balanced(p)))
            at += span
    if vtt:
        body = "\n\n".join(f"{vtt_time(a)} --> {vtt_time(b)}\n{t}" for a, b, t in out)
        return "WEBVTT\n\n" + body + "\n"
    return "\n\n".join(f"{i}\n{vtt_time(a).replace('.', ',')} --> {vtt_time(b).replace('.', ',')}\n{t}"
                       for i, (a, b, t) in enumerate(out, 1)) + "\n"


# ============================================================ frames and video
def state_images(work: Path) -> dict:
    """Draw every slide in every state, once."""
    images, total = {}, len(script.SLIDES)
    images["title"], images["end"] = title_card(), end_card()
    for si, slide in enumerate(script.SLIDES):
        n_states = len(slide["builds"]) + 1
        for state in range(n_states):
            c = chrome(slide, si + 1, total)
            DRAW[slide["key"]](state, c)
            images[(si, state)] = c[0]
    return images


def render_video(narration, rate, events, cues, chapters, duration, out_dir: Path, work: Path, quiet=False):
    frames = work / "frames"
    shutil.rmtree(frames, ignore_errors=True)
    frames.mkdir(parents=True)
    images = state_images(work)
    saved = {}

    def path_of(key):
        if key not in saved:
            p = frames / f"s{len(saved):03d}.png"
            images[key].save(p, compress_level=1)
            saved[key] = p
        return saved[key]

    def key_of(e):
        return "title" if e["kind"] == "title" else "end" if e["kind"] == "end" else (e["slide"], e["state"])

    entries, frame_i = [], 0
    for idx, e in enumerate(events):
        t0 = e["t"]
        t1 = events[idx + 1]["t"] if idx + 1 < len(events) else duration
        key = key_of(e)
        fade = 0.0 if idx == 0 else min(e.get("fade", FADE_STEP), max(0.0, t1 - t0 - 0.05))
        # a dissolve from the previous picture, drawn frame by frame
        n_fade = int(round(fade * FPS))
        if n_fade:
            prev = images[key_of(events[idx - 1])]
            for f in range(1, n_fade + 1):
                a = f / (n_fade + 1)
                a = a * a * (3 - 2 * a)            # ease in and out
                p = frames / f"x{frame_i:05d}.png"
                Image.blend(prev, images[key], a).save(p, compress_level=1)
                frame_i += 1
                entries.append((p, 1 / FPS))
        entries.append((path_of(key), max(1 / FPS, (t1 - t0) - n_fade / FPS)))
    listing = frames / "list.txt"
    with open(listing, "w") as fh:
        for p, dur in entries:
            fh.write(f"file '{p.as_posix()}'\nduration {dur:.4f}\n")
        fh.write(f"file '{entries[-1][0].as_posix()}'\n")

    # sound: write, then level it to broadcast loudness
    raw = work / "narration.wav"
    pcm = (np.clip(narration, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(raw), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(rate), w.writeframes(pcm.tobytes())
    (work / "captions.srt").write_text(captions(cues, vtt=False), encoding="utf-8")
    meta = [";FFMETADATA1", f"title={script.LESSON}", "artist=Minet Innovation Academy"]
    ends = [c["start"] for c in chapters[1:]] + [duration]
    for c, end in zip([{"title": "Title", "start": 0.0}] + chapters, [chapters[0]["start"]] + ends):
        meta += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={int(c['start'] * 1000)}", f"END={int(end * 1000)}", f"title={c['title']}"]
    (work / "meta.txt").write_text("\n".join(meta), encoding="utf-8")

    ffmpeg = shutil.which("ffmpeg")
    out = out_dir / f"{NAME}.mp4"
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
           "-i", str(raw), "-i", str(work / "captions.srt"), "-i", str(work / "meta.txt"),
           "-map", "0:v", "-map", "1:a", "-map", "2:s", "-map_metadata", "3",
           "-vf", f"fps={FPS},format=yuv420p", "-c:v", "libx264", "-preset", "medium", "-crf", "17",
           "-tune", "stillimage", "-profile:v", "high", "-movflags", "+faststart",
           "-af", f"apad=pad_dur=8,loudnorm=I=-16:TP=-1.5:LRA=9,aresample=48000,atrim=0:{duration:.3f}",
           "-c:a", "aac", "-b:a", "192k",
           "-c:s", "mov_text", "-metadata:s:s:0", "language=eng", "-t", f"{duration:.3f}", str(out)]
    subprocess.run(cmd, check=True)

    (out_dir / f"{NAME}.vtt").write_text(captions(cues, vtt=True), encoding="utf-8")
    (out_dir / f"{NAME}.chapters.json").write_text(
        json.dumps([{"title": c["title"], "start": c["start"]} for c in chapters], indent=2), encoding="utf-8")
    images[(0, len(script.SLIDES[0]["builds"]))].save(out_dir / f"{NAME}-poster.png")
    return out


# ============================================================ command line
def preview(out_dir: Path):
    """Draw every state of every slide and a contact sheet, without the voice."""
    out_dir.mkdir(parents=True, exist_ok=True)
    images = state_images(out_dir)
    tiles = [images["title"]] + [images[(si, len(s["builds"]))] for si, s in enumerate(script.SLIDES)] + [images["end"]]
    for name, im in [("title", tiles[0])] + [(f"slide-{i}", im) for i, im in enumerate(tiles[1:-1], 1)] + [("end", tiles[-1])]:
        im.save(out_dir / f"{name}.png")
    cols, tw, th = 3, 640, 360
    sheet = Image.new("RGB", (cols * tw, math.ceil(len(tiles) / cols) * th), WHITE)
    for i, im in enumerate(tiles):
        sheet.paste(im.resize((tw, th), Image.LANCZOS), ((i % cols) * tw, (i // cols) * th))
    sheet.save(out_dir / "contact.png")
    print("slides drawn in", out_dir)


def samples(voices: list[str], url: str, out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    text = " ".join(script.SLIDES[0]["sentences"][:3]) + " " + script.SLIDES[3]["sentences"][1]
    for v in voices:
        data, rate = speak(text, v, url)
        wav = out_dir / f"{v}.wav"
        pcm = (np.clip(data, -1, 1) * 32767).astype(np.int16)
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(rate), w.writeframes(pcm.tobytes())
        subprocess.run([shutil.which("ffmpeg"), "-y", "-loglevel", "error", "-i", str(wav), "-b:a", "128k",
                        str(out_dir / f"voice-{v}.mp3")], check=True)
        wav.unlink()
        print("sample:", v)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--preview", action="store_true")
    ap.add_argument("--samples", nargs="*", metavar="VOICE")
    ap.add_argument("--voice", default=os.getenv("P05_VOICE", "bm_george"))
    ap.add_argument("--url", default=os.getenv("KOKORO_URL", "http://127.0.0.1:8880/v1"))
    ap.add_argument("--out", default=str(MEDIA))
    ap.add_argument("--tts-only", action="store_true", help="record the sentences and stop (for slow computers)")
    a = ap.parse_args()
    out = Path(a.out)
    if a.preview:
        return preview(Path(os.getenv("P05_PREVIEW_DIR") or "/tmp/p05-preview"))
    if a.samples is not None:
        return samples(a.samples or ["bm_george", "bm_lewis", "bm_daniel", "bf_emma"], a.url, out / "voice-samples")
    if not shutil.which("ffmpeg"):
        sys.exit("FFmpeg is not installed.")
    narration, rate, events, cues, chapters, duration = build_timeline(a.voice, a.url)
    print(f"Recorded {len(cues)} sentences ({script.words()} words), {duration:.0f} seconds in all.")
    if a.tts_only:
        return
    out.mkdir(parents=True, exist_ok=True)
    work = CACHE / "work"
    work.mkdir(parents=True, exist_ok=True)
    path = render_video(narration, rate, events, cues, chapters, duration, out, work)
    print("Wrote", path, f"({path.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
