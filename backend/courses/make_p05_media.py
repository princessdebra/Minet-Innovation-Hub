"""Make the media for Course 5 (Introduction to Digital Innovation).

    python -m courses.make_p05_media

Writes into courses/media/p05/:
  digitisation-to-transformation.png, ten-types-of-innovation.png, three-horizons.png,
  adoption-curve.png, mpesa-how-it-works.png, four-pillars.png,
  three-cases-ten-types.png, small-experiment-loop.png            (Pillow, eight diagrams, each used once)
  ten-types-worksheet.pdf                                         (reportlab)
  course-thumbnail.png                                            (Pillow)

The lesson video is not made here. Its script and slides live in p05_digital_innovation.py, and the
worker records the narration and builds the video (see queue_videos in course_builder.py).
"""
import math
from pathlib import Path

from PIL import Image, ImageDraw
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from tools import make_course_video as video

MEDIA = Path(__file__).resolve().parent / "media" / "p05"

# Colours follow the website and the Course 4 templates.
INK, RED, GREY = (15, 23, 42), (226, 26, 34), (100, 116, 139)
LINE, PALE, WHITE = (203, 213, 225), (241, 245, 249), (255, 255, 255)
SLATE, STEEL, SKY = (51, 65, 85), (71, 85, 105), (148, 163, 184)
W, H = 1600, 900


# ------------------------------------------------------------------ drawing helpers
def fnt(weight, size):
    return video.font(weight, size)


def lines_of(draw, text, font, width):
    words, lines, line = text.split(), [], ""
    for word in words:
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=font) <= width or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def text(draw, xy, value, weight, size, fill, width=None, gap=8, anchor="l"):
    """Draw wrapped text. Returns the y position below the last line."""
    font = fnt(weight, size)
    x, y = xy
    for line in (lines_of(draw, value, font, width) if width else [value]):
        w = draw.textlength(line, font=font)
        draw.text((x - w / 2 if anchor == "c" else x, y), line, font=font, fill=fill)
        y += size + gap
    return y


def canvas_image(title, subtitle):
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, 14), fill=RED)
    text(d, (48, 40), title, "Bold", 46, INK)
    text(d, (48, 100), subtitle, "Regular", 26, GREY)
    return img, d


def footer(d, note, brand=True, y=None):
    text(d, (48, H - 44 if y is None else y), note, "Regular", 20, GREY)
    if brand:
        text(d, (W - 48 - d.textlength("Minet Innovation Academy", font=fnt("Regular", 20)), H - 44),
             "Minet Innovation Academy", "Regular", 20, GREY)


# ------------------------------------------------------------------ diagram 1: the three steps
def make_steps(path):
    img, d = canvas_image("From paper to a new way of working",
                          "Three steps, each one going further than the one before")
    steps = [
        ("1", "Digitisation", "Paper becomes digital files",
         "The work does not change. The information is easier to store and find.",
         "Example: scan a paper claim form into a PDF.", SKY),
        ("2", "Digitalisation", "Digital tools improve a process",
         "The business is the same. The process is faster and simpler.",
         "Example: clients send claims through an online portal and the claim is routed automatically.", STEEL),
        ("3", "Digital transformation", "The business itself changes",
         "New offer, new way to earn, new client experience.",
         "Example: cover that switches on only for the time it is needed, arranged on a phone.", RED),
    ]
    base, col_w, gap, x0 = H - 110, 480, 30, 48
    heights = [400, 510, 620]
    for i, (num, name, tag, change, example, colour) in enumerate(steps):
        x = x0 + i * (col_w + gap)
        top = base - heights[i]
        d.rounded_rectangle((x, top, x + col_w, base), radius=18, fill=PALE, outline=LINE, width=2)
        d.rounded_rectangle((x, top, x + col_w, top + 96), radius=18, fill=colour)
        d.rectangle((x, top + 60, x + col_w, top + 96), fill=colour)
        d.ellipse((x + 22, top + 20, x + 76, top + 74), fill=WHITE)
        text(d, (x + 49, top + 24), num, "Bold", 36, colour, anchor="c")
        text(d, (x + 96, top + 28), name, "Bold", 34, WHITE, width=col_w - 110)
        y = text(d, (x + 26, top + 118), tag, "SemiBold", 28, INK, width=col_w - 52)
        y = text(d, (x + 26, y + 6), change, "Regular", 24, SLATE, width=col_w - 52)
        text(d, (x + 26, y + 10), example, "Regular", 23, GREY, width=col_w - 52)
    footer(d, "Examples are illustrative.")
    img.save(path)


# ------------------------------------------------------------------ diagram 2: the ten types
TEN = {
    "Configuration": [("Profit model", "How do we make money?", True), ("Network", "Who do we work with?", True),
                      ("Structure", "How do we organise our people and assets?", False),
                      ("Process", "How do we do the work?", False)],
    "Offering": [("Product performance", "What does the product do?", True),
                 ("Product system", "What goes well with it?", False)],
    "Experience": [("Service", "How do we support the client?", True), ("Channel", "How do clients reach us?", True),
                   ("Brand", "How do we show who we are?", False),
                   ("Customer engagement", "How do clients deal with us over time?", False)],
}


def make_ten_types(path):
    img, d = canvas_image("The ten types of innovation",
                          "Most strong innovations combine several types, not only a better product")
    panels = [("Configuration", "How the business is set up", 20, 590), ("Offering", "What we sell", 630, 330),
              ("Experience", "How clients feel it", 980, 600)]
    top, bottom = 150, H - 100
    n = 0
    for name, sub, x, w in panels:
        d.rounded_rectangle((x, top, x + w, bottom), radius=16, fill=PALE, outline=LINE, width=2)
        text(d, (x + 24, top + 16), name, "Bold", 34, INK)
        text(d, (x + 24, top + 62), sub, "Regular", 22, GREY)
        cards = TEN[name]
        cols = 1 if name == "Offering" else 2
        rows = math.ceil(len(cards) / cols)
        cw = (w - 24 * (cols + 1)) / cols
        ch = (bottom - top - 120 - 20 * (rows - 1)) / rows
        for i, (label, question, used) in enumerate(cards):
            n += 1
            cx = x + 24 + (i % cols) * (cw + 24)
            cy = top + 106 + (i // cols) * (ch + 20)
            d.rounded_rectangle((cx, cy, cx + cw, cy + ch), radius=12, fill=WHITE, outline=LINE, width=2)
            d.ellipse((cx + 16, cy + 16, cx + 58, cy + 58), fill=INK)
            text(d, (cx + 37, cy + 19), str(n), "Bold", 24, WHITE, anchor="c")
            y = text(d, (cx + 72, cy + 16), label, "Bold", 26, INK, width=cw - 130, gap=4)
            text(d, (cx + 18, max(y, cy + 72) + 12), question, "Regular", 23, SLATE, width=cw - 36)
            if used:
                d.ellipse((cx + cw - 38, cy + 18, cx + cw - 16, cy + 40), fill=RED)
    d.ellipse((48, H - 60, 68, H - 40), fill=RED)
    text(d, (80, H - 64), "Types that M-Pesa used, on one reading of the case", "Regular", 21, GREY)
    text(d, (W - 48 - d.textlength("Source: Keeley, Pikkel, Quinn and Walters (2013), Doblin", font=fnt("Regular", 20)), H - 62),
         "Source: Keeley, Pikkel, Quinn and Walters (2013), Doblin", "Regular", 20, GREY)
    img.save(path)


# ------------------------------------------------------------------ diagram 3: the three horizons
def make_horizons(path):
    img, d = canvas_image("Three horizons: balancing today and tomorrow",
                          "A common starting point for sharing innovation effort. It is a guide, not a rule.")
    items = [
        ("Horizon 1", "Core", 70, 10, "Improve today's business for today's clients.", SLATE),
        ("Horizon 2", "Adjacent", 20, 20, "Build next to the core: new clients or new offers.", STEEL),
        ("Horizon 3", "Transformational", 10, 70, "Bold bets on new markets or new needs.", RED),
    ]
    col_w, x0, centre_y = 500, 50, 385
    for i, (hz, name, share, ret, blurb, colour) in enumerate(items):
        cx = x0 + i * (col_w + 20) + col_w / 2
        r = 10 + 170 * math.sqrt(share / 70)
        d.ellipse((cx - r, centre_y - r, cx + r, centre_y + r), fill=colour)
        text(d, (cx, centre_y - 48), f"{share}%", "Bold", 72 if share > 10 else 56, WHITE, anchor="c")
        if share > 10:
            text(d, (cx, centre_y + 26), name, "SemiBold", 26, WHITE, anchor="c")
        text(d, (cx, 590), f"Horizon {i + 1}: {name}", "Bold", 32, INK, anchor="c")
        text(d, (cx, 640), blurb, "Regular", 23, SLATE, width=col_w - 80, anchor="c", gap=6)
    text(d, (48, 146), "Bubble size = typical share of innovation effort in outperforming firms", "SemiBold", 23, INK)
    d.rounded_rectangle((48, 752, W - 48, 812), radius=12, fill=PALE, outline=LINE, width=2)
    text(d, (W / 2, 768), "Share of long-term returns in the same study:   Core about 10%   |   Adjacent about 20%   |   Transformational about 70%",
         "SemiBold", 24, INK, anchor="c")
    footer(d, "Source: Nagji and Tuff, Managing Your Innovation Portfolio, HBR, May 2012. Three horizons: McKinsey.", brand=False)
    img.save(path)


# ------------------------------------------------------------------ diagram 4: the adoption curve
def make_adoption(path):
    img, d = canvas_image("How a new idea spreads",
                          "People adopt at different speeds. Plan for each group, not only the keen ones.")
    groups = [("Innovators", 2.5, SKY), ("Early adopters", 13.5, STEEL), ("Early majority", 34, SLATE),
              ("Late majority", 34, SLATE), ("Laggards", 16, SKY)]
    left, right, base, peak = 90, W - 90, 640, 330
    # bell shape over x in [-3, 3] standard deviations; boundaries at -2, -1, 0, +1
    bounds = [-3.0, -2.0, -1.0, 0.0, 1.0, 3.0]

    def px(z):
        return left + (z + 3) / 6 * (right - left)

    def py(z):
        return base - (base - peak) * math.exp(-z * z / 2) - 0
    for (name, pct, colour), z0, z1 in zip(groups, bounds, bounds[1:]):
        pts = [(px(z0), base)] + [(px(z0 + (z1 - z0) * k / 40), py(z0 + (z1 - z0) * k / 40)) for k in range(41)] + [(px(z1), base)]
        d.polygon(pts, fill=colour, outline=WHITE)
        mid = (px(z0) + px(z1)) / 2
        text(d, (mid, base + 14), name, "SemiBold", 25, INK, anchor="c")
        text(d, (mid, base + 52), f"{pct:g}%", "Bold", 32, RED if name == "Early adopters" else INK, anchor="c")
    # the chasm between early adopters and the early majority
    gx = px(-1.0)
    d.line((gx, 300, gx, base), fill=RED, width=4)
    d.rounded_rectangle((gx - 250, 150, gx + 250, 214), radius=10, fill=WHITE, outline=RED, width=3)
    text(d, (gx, 160), "The chasm (Geoffrey Moore)", "Bold", 28, RED, anchor="c")
    text(d, (gx, 232), "Many ideas stall here: keen early users are not enough for the mainstream.",
         "Regular", 22, SLATE, width=460, anchor="c", gap=4)
    footer(d, "Source: Everett Rogers, Diffusion of Innovations. The chasm idea is from Geoffrey Moore, Crossing the Chasm.", brand=False)
    img.save(path)


# ------------------------------------------------------------------ small drawing pieces
def arrow(d, x1, y1, x2, y2, colour=GREY, width=5):
    """A straight arrow with a head at (x2, y2)."""
    d.line((x1, y1, x2, y2), fill=colour, width=width)
    angle = math.atan2(y2 - y1, x2 - x1)
    for side in (-1, 1):
        a = angle + math.pi + side * 0.45
        d.line((x2, y2, x2 + 26 * math.cos(a), y2 + 26 * math.sin(a)), fill=colour, width=width)


def pill(d, x, y, label, fill, ink=WHITE, size=21):
    w = d.textlength(label, font=fnt("SemiBold", size)) + 36
    d.rounded_rectangle((x, y, x + w, y + size + 20), radius=(size + 20) / 2, fill=fill)
    text(d, (x + 18, y + 8), label, "SemiBold", size, ink)
    return w


# ------------------------------------------------------------------ diagram 5: how M-Pesa moves money
def make_mpesa(path):
    img, d = canvas_image("How M-Pesa moves money",
                          "A simple flow, and the type of innovation at work in each step")
    steps = [
        ("1", "Cash in", "A person gives cash to a local agent. The agent adds the same amount to their phone account.",
         "Network and channel: agents", SLATE),
        ("2", "On the phone", "The amount shows on the phone, ready to use. A bank account is not needed.",
         "Product performance", STEEL),
        ("3", "Send", "They choose a person and an amount from a menu on the SIM card. It works on a basic phone.",
         "Service: a simple menu", SLATE),
        ("4", "Cash out", "The person who receives it can show their phone to an agent and take cash.",
         "Network and channel: agents", STEEL),
    ]
    cw, gap, x0, top, ch = 331, 60, 48, 200, 280
    for i, (num, title, body, tag, colour) in enumerate(steps):
        x = x0 + i * (cw + gap)
        d.rounded_rectangle((x, top, x + cw, top + ch), radius=16, fill=PALE, outline=LINE, width=2)
        d.rounded_rectangle((x, top, x + cw, top + 78), radius=16, fill=colour)
        d.rectangle((x, top + 50, x + cw, top + 78), fill=colour)
        d.ellipse((x + 18, top + 16, x + 62, top + 60), fill=WHITE)
        text(d, (x + 40, top + 18), num, "Bold", 30, colour, anchor="c")
        text(d, (x + 78, top + 22), title, "Bold", 28, WHITE, width=cw - 90)
        text(d, (x + 24, top + 98), body, "Regular", 24, SLATE, width=cw - 48, gap=7)
        pill(d, x + 18, top + ch + 24, tag, RED if "Network" in tag else INK, size=19)
        if i < 3:
            arrow(d, x + cw + 8, top + ch / 2, x + cw + gap - 8, top + ch / 2, GREY)
    d.rounded_rectangle((48, 640, W - 48, 720), radius=14, fill=PALE, outline=LINE, width=2)
    text(d, (W / 2, 662), "Small fees on transactions pay for the service  (profit model)", "SemiBold", 28, INK, anchor="c")
    footer(d, "Source: company histories from Safaricom and Vodafone, and the FSD Kenya history of M-PESA.", brand=False, y=760)
    img.crop((0, 0, W, 815)).save(path)


# ------------------------------------------------------------------ diagram 6: the four pillars
def make_pillars(path):
    img, d = canvas_image("Four things must move together",
                          "Technology alone rarely changes a business. These four tend to stall together.")
    cards = [
        ("Technology", "Tools that fit the job and connect to the systems you already have.",
         "It stalls when new software cannot talk to old systems."),
        ("Process", "Work is redesigned around the client, not copied from paper.",
         "It stalls when a paper process is simply moved onto a screen."),
        ("People's skills", "Colleagues learn the new tools and feel trusted to use them.",
         "It stalls when training comes late or not at all."),
        ("Culture", "Teams share goals, test small and learn from what happens.",
         "It stalls when each team protects its own targets."),
    ]
    cw, ch, gx, gy, x0, y0 = 700, 270, 80, 40, 60, 160
    for i, (name, means, stalls) in enumerate(cards):
        x = x0 + (i % 2) * (cw + gx)
        y = y0 + (i // 2) * (ch + gy)
        d.rounded_rectangle((x, y, x + cw, y + ch), radius=16, fill=PALE, outline=LINE, width=2)
        d.rectangle((x, y + 24, x + 10, y + ch - 24), fill=RED)
        text(d, (x + 36, y + 22), name, "Bold", 36, INK)
        yy = text(d, (x + 36, y + 82), means, "Regular", 26, SLATE, width=cw - 70, gap=7)
        text(d, (x + 36, yy + 14), stalls, "SemiBold", 24, GREY, width=cw - 70, gap=7)
    cx, cy, r = W // 2, y0 + ch + gy // 2, 92
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=RED, outline=WHITE, width=8)
    text(d, (cx, cy - 36), "Value for", "Bold", 26, WHITE, anchor="c")
    text(d, (cx, cy - 4), "the client", "Bold", 26, WHITE, anchor="c")
    footer(d, "Source: industry white papers on digital change (Alemba, 2017; McKinsey Global Institute, 2015).", brand=False, y=775)
    img.crop((0, 0, W, 830)).save(path)


# ------------------------------------------------------------------ diagram 7: three cases, ten types
CASES = ["M-Pesa", "Pula", "Lemonade"]
CASE_NOTE = ["Kenya, 2007", "Kenya, 2015", "USA, 2015"]
# One reading of each case. 1 = the type is clearly at work.
CASE_MAP = {
    "Profit model": (1, 1, 1), "Network": (1, 1, 0), "Structure": (0, 0, 0), "Process": (0, 1, 1),
    "Product performance": (1, 0, 0), "Product system": (0, 1, 0), "Service": (1, 1, 1),
    "Channel": (1, 1, 1), "Brand": (0, 0, 1), "Customer engagement": (0, 0, 1),
}
GROUP_OF = {n: g for g, items in TEN.items() for n, _, _ in items}


def make_cases(path):
    img, d = canvas_image("Three cases, ten types",
                          "Which types of innovation are clearly at work in each case? One reading, not the only one.")
    left, label_w, col_w = 48, 480, 350
    top, head_h, row_h = 150, 80, 53
    for c, name in enumerate(CASES):
        x = left + label_w + c * col_w
        d.rounded_rectangle((x + 8, top, x + col_w - 8, top + head_h), radius=12, fill=INK)
        text(d, (x + col_w / 2, top + 10), name, "Bold", 30, WHITE, anchor="c")
        text(d, (x + col_w / 2, top + 48), CASE_NOTE[c], "Regular", 21, SKY, anchor="c")
    totals = [0, 0, 0]
    colours = {"Configuration": SLATE, "Offering": STEEL, "Experience": RED}
    for r, (name, marks) in enumerate(CASE_MAP.items()):
        y = top + head_h + 12 + r * row_h
        if r % 2 == 0:
            d.rectangle((left, y, left + label_w + 3 * col_w, y + row_h), fill=PALE)
        d.rectangle((left, y, left + 8, y + row_h), fill=colours[GROUP_OF[name]])
        text(d, (left + 26, y + 12), name, "SemiBold", 25, INK)
        text(d, (left + 330, y + 17), GROUP_OF[name], "Regular", 18, GREY)
        for c, mark in enumerate(marks):
            cx = left + label_w + c * col_w + col_w / 2
            if mark:
                totals[c] += 1
                d.ellipse((cx - 14, y + row_h / 2 - 14, cx + 14, y + row_h / 2 + 14), fill=RED)
            else:
                d.ellipse((cx - 5, y + row_h / 2 - 5, cx + 5, y + row_h / 2 + 5), fill=LINE)
    y = top + head_h + 12 + len(CASE_MAP) * row_h + 10
    text(d, (left + 26, y + 8), "Types clearly at work", "Bold", 25, INK)
    for c, n in enumerate(totals):
        cx = left + label_w + c * col_w + col_w / 2
        text(d, (cx, y + 4), str(n), "Bold", 38, RED, anchor="c")
    footer(d, "Source: the Doblin ten types (Keeley and others, 2013), applied to company histories and public descriptions.", brand=False)
    img.save(path)


# ------------------------------------------------------------------ diagram 8: the small experiment loop
def make_loop(path):
    img, d = canvas_image("A small experiment, step by step",
                          "Quick and low cost, with a few real clients or colleagues")
    steps = [("1", "Pick one question", "What is the one thing you most need to find out?"),
             ("2", "Try it small", "Test with a few people, for a few weeks."),
             ("3", "Look at what happened", "What did people do and say? What surprised you?"),
             ("4", "Decide", "Carry on, change it, or stop.")]
    cw, gap, x0, top, ch = 331, 60, 48, 190, 310
    for i, (num, title, body) in enumerate(steps):
        x = x0 + i * (cw + gap)
        colour = RED if i == 3 else SLATE
        d.rounded_rectangle((x, top, x + cw, top + ch), radius=16, fill=PALE, outline=LINE, width=2)
        d.ellipse((x + 22, top + 22, x + 78, top + 78), fill=colour)
        text(d, (x + 50, top + 28), num, "Bold", 36, WHITE, anchor="c")
        yy = text(d, (x + 24, top + 96), title, "Bold", 29, INK, width=cw - 48, gap=6)
        text(d, (x + 24, yy + 8), body, "Regular", 24, SLATE, width=cw - 48, gap=7)
        if i < 3:
            arrow(d, x + cw + 8, top + ch / 2, x + cw + gap - 8, top + ch / 2, GREY)
    # the way back: use what you learned in the next test
    y_back, x_start, x_end = top + ch + 70, x0 + 3 * (cw + gap) + cw / 2, x0 + cw / 2
    d.line((x_start, top + ch + 4, x_start, y_back), fill=GREY, width=5)
    d.line((x_start, y_back, x_end, y_back), fill=GREY, width=5)
    arrow(d, x_end, y_back, x_end, top + ch + 6, GREY)
    text(d, (W / 2, y_back + 14), "Use what you learned in the next test", "SemiBold", 26, GREY, anchor="c")
    x = 48
    for label in ("One question", "A few people", "A few weeks", "Low cost"):
        x += pill(d, x, 720, label, INK, size=24) + 18
    footer(d, "A small experiment makes it easier for cautious teams to say yes, because it costs little and teaches a lot.", brand=False, y=800)
    img.crop((0, 0, W, 850)).save(path)


# ------------------------------------------------------------------ the worksheet (PDF)
RPINK = colors.HexColor("#e21a22")
RINK, RGREY, RLINE = colors.HexColor("#0f172a"), colors.HexColor("#64748b"), colors.HexColor("#cbd5e1")
PW, PH = A4
M = 40


def make_worksheet(path):
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setFillColor(RPINK)
    c.rect(0, PH - 14, PW, 14, stroke=0, fill=1)
    c.setFillColor(RINK)
    c.setFont("Helvetica-Bold", 20)
    c.drawString(M, PH - 52, "Ten types check")
    c.setFillColor(RGREY)
    c.setFont("Helvetica", 10)
    c.drawString(M, PH - 68, "Look at one idea through all ten types of innovation, not only the product.")

    def box(x, y, w, h, label, hint=""):
        c.setStrokeColor(RLINE)
        c.rect(x, y, w, h, stroke=1, fill=0)
        c.setFillColor(RINK)
        c.setFont("Helvetica-Bold", 10)
        c.drawString(x + 8, y + h - 16, label)
        if hint:
            c.setFillColor(RGREY)
            c.setFont("Helvetica", 8.5)
            c.drawString(x + 8, y + h - 28, hint)

    box(M, PH - 142, PW - 2 * M, 60, "The idea", "One or two sentences. It can be a new idea or an improvement you already have in mind.")
    top = PH - 160
    c.setFillColor(RINK)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(M, top, "Type")
    c.drawString(M + 150, top, "The question")
    c.drawString(M + 340, top, "Used?")
    c.drawString(M + 395, top, "How it could show up in this idea")
    rows = [("Configuration", None, None)] + [(n, q, None) for n, q, _ in TEN["Configuration"]] + \
           [("Offering", None, None)] + [(n, q, None) for n, q, _ in TEN["Offering"]] + \
           [("Experience", None, None)] + [(n, q, None) for n, q, _ in TEN["Experience"]]
    y = top - 12
    for name, question, _ in rows:
        if question is None:
            c.setFillColor(colors.HexColor("#f1f5f9"))
            c.rect(M, y - 6, PW - 2 * M, 18, stroke=0, fill=1)
            c.setFillColor(RPINK)
            c.setFont("Helvetica-Bold", 9)
            c.drawString(M + 6, y, name.upper())
            y -= 20
            continue
        c.setFillColor(RINK)
        c.setFont("Helvetica-Bold", 9.5)
        c.drawString(M + 6, y, name)
        c.setFillColor(RGREY)
        c.setFont("Helvetica", 8.5)
        c.drawString(M + 150, y, question[:40])
        c.setStrokeColor(RLINE)
        for k, label in enumerate(("Yes", "Could")):
            c.rect(M + 340 + k * 26 - 4, y - 3, 8, 8, stroke=1, fill=0)
        c.setFont("Helvetica", 7)
        c.drawString(M + 336, y - 12, "Yes   Could")
        c.line(M + 395, y - 2, PW - M, y - 2)
        y -= 30
    y -= 8
    box(M, y - 52, (PW - 2 * M) / 2 - 6, 52, "How many types does the idea use now?", "")
    box(M + (PW - 2 * M) / 2 + 6, y - 52, (PW - 2 * M) / 2 - 6, 52, "Which horizon is it?", "Horizon 1 core   Horizon 2 adjacent   Horizon 3 transformational")
    y -= 70
    box(M, y - 70, PW - 2 * M, 70, "One type you could add, and one small experiment to test it",
        "What would you try with a few clients or colleagues, over a few weeks?")
    c.setFillColor(RGREY)
    c.setFont("Helvetica", 8)
    c.drawString(M, 24, "Minet Innovation Academy  |  Introduction to Digital Innovation  |  Template for practice use")
    c.drawRightString(PW - M, 24, "Types from Keeley, Pikkel, Quinn and Walters (2013)")
    c.showPage()
    c.save()


def make_thumbnail(path):
    video.poster({"kind": "title", "label": "DIGITAL  |  EXPLORER", "heading": "Introduction to Digital Innovation",
                  "lines": ["About 30 minutes"]}, path)


if __name__ == "__main__":
    MEDIA.mkdir(parents=True, exist_ok=True)
    make_steps(MEDIA / "digitisation-to-transformation.png")
    make_ten_types(MEDIA / "ten-types-of-innovation.png")
    make_horizons(MEDIA / "three-horizons.png")
    make_adoption(MEDIA / "adoption-curve.png")
    make_mpesa(MEDIA / "mpesa-how-it-works.png")
    make_pillars(MEDIA / "four-pillars.png")
    make_cases(MEDIA / "three-cases-ten-types.png")
    make_loop(MEDIA / "small-experiment-loop.png")
    make_worksheet(MEDIA / "ten-types-worksheet.pdf")
    make_thumbnail(MEDIA / "course-thumbnail.png")
    print("Media is in", MEDIA)
