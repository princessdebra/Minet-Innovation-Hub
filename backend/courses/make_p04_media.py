"""Make the media for Course 4 (Problem Definition & Root Cause Analysis).

    python -m courses.make_p04_media

Writes into courses/media/p04/:
  problem-statement-canvas.pdf, five-whys-worksheet.pdf      (reportlab)
  course-thumbnail.png                                       (Pillow)
  five-whys-in-one-minute.mp4, more-than-one-cause.mp4       (needs ffmpeg on the PATH)

The scene files (*.scenes.json) are kept next to the output, so a video can be edited and rebuilt.
Without ffmpeg the PDFs and thumbnail are still made, and the videos are skipped.
"""
import json
import shutil
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from tools import make_course_video as video

MEDIA = Path(__file__).resolve().parent / "media" / "p04"
INK, RED, GREY, LINE = colors.HexColor("#0f172a"), colors.HexColor("#e21a22"), colors.HexColor("#64748b"), colors.HexColor("#cbd5e1")
W, H = A4
M = 40

TITLE = "INNOVATION ACADEMY"

SCENES = {
    "five-whys-in-one-minute": [
        {"kind": "title", "label": TITLE, "heading": "The 5 Whys in one minute",
         "lines": ["Problem Definition & Root Cause Analysis"], "secs": 5},
        {"kind": "body", "label": "WHAT IT IS", "heading": "Ask why, again and again",
         "lines": ["Start with a problem.", "Ask why it happened.", "Turn each answer into the next question."], "secs": 9},
        {"kind": "body", "label": "WHERE IT CAME FROM", "heading": "A simple idea from Toyota",
         "lines": ["Sakichi Toyoda used it at Toyota.", "Five is a guide, not a rule.", "Three to seven whys is normal."], "secs": 9},
        {"kind": "body", "label": "AN EXAMPLE (ILLUSTRATIVE)", "heading": "A renewal notice went out late",
         "lines": ["Why? It was not checked in time.", "Why? The checker was away.", "Why? Nobody covers absences."], "secs": 9},
        {"kind": "body", "label": "SYMPTOM OR ROOT CAUSE?", "heading": "Two kinds of fix",
         "lines": ["Symptom fix: send this notice today.", "Root cause fix: arrange cover for checks."], "secs": 9},
        {"kind": "body", "label": "THE RULES", "heading": "Keep it fair and factual",
         "lines": ["Look at the process, not the person.", "Check each answer with evidence.", "Read it backwards using 'therefore'."], "secs": 9},
    ],
    "more-than-one-cause": [
        {"kind": "title", "label": TITLE, "heading": "When there is more than one cause",
         "lines": ["Why Trees and AND gates"], "secs": 5},
        {"kind": "body", "label": "ONE QUESTION, MANY ANSWERS", "heading": "A why can have several answers",
         "lines": ["A late claim update may have many causes.", "Write them all down first.", "Then use evidence to see which are true."], "secs": 9},
        {"kind": "body", "label": "THE WHY TREE", "heading": "Branches show every cause",
         "lines": ["Put the problem at the top.", "Add each possible cause below it.", "Follow the branches the evidence supports."], "secs": 9},
        {"kind": "body", "label": "AND GATES", "heading": "Sometimes two causes work together",
         "lines": ["Both must be present for the problem to happen.", "For example: a wrong detail AND no second check.", "Fixing either one can stop it."], "secs": 9},
        {"kind": "body", "label": "LIMITS", "heading": "What the method cannot do alone",
         "lines": ["Different teams can reach different answers.", "People often stop too early.", "A team and a facilitator help a lot."], "secs": 9},
        {"kind": "body", "label": "NEXT STEP", "heading": "Try it on a real problem",
         "lines": ["Use the 5 Whys worksheet.", "Ask what the evidence says.", "Check the logic with a colleague."], "secs": 9},
    ],
}


# ---------------------------------------------------------------- PDFs
def header(c, title, subtitle):
    c.setFillColor(RED)
    c.rect(0, H - 14, W, 14, stroke=0, fill=1)
    c.setFillColor(INK)
    c.setFont("Helvetica-Bold", 20)
    c.drawString(M, H - 52, title)
    c.setFillColor(GREY)
    c.setFont("Helvetica", 10)
    c.drawString(M, H - 68, subtitle)


def footer(c, page_note=""):
    c.setFillColor(GREY)
    c.setFont("Helvetica", 8)
    c.drawString(M, 24, "Minet Innovation Academy  |  Problem Definition & Root Cause Analysis  |  Template for practice use")
    if page_note:
        c.drawRightString(W - M, 24, page_note)


def field(c, x, y, w, h, label, hint=""):
    c.setStrokeColor(LINE)
    c.setLineWidth(1)
    c.rect(x, y, w, h, stroke=1, fill=0)
    c.setFillColor(INK)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(x + 8, y + h - 16, label)
    if hint:
        c.setFillColor(GREY)
        c.setFont("Helvetica", 8.5)
        c.drawString(x + 8, y + h - 28, hint)


def make_canvas_pdf(path):
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setTitle("Problem statement canvas")
    c.setAuthor("Minet Innovation Academy")
    header(c, "Problem statement canvas", "Describe the problem clearly before you think about a solution.")
    top, gap = H - 90, 10
    half = (W - 2 * M - gap) / 2
    row_h = 78
    y = top - row_h
    field(c, M, y, W - 2 * M, row_h - 20, "Problem in a few words", "A short title. Leave the solution out.")
    y -= row_h
    field(c, M, y, half, row_h - 10, "Who is affected? (Who)", "Clients, colleagues or teams.")
    field(c, M + half + gap, y, half, row_h - 10, "What happens? (What)", "Describe it in plain words.")
    y -= row_h
    field(c, M, y, half, row_h - 10, "When does it happen? (When)", "Time of day, time of year, or the step in the process.")
    field(c, M + half + gap, y, half, row_h - 10, "Where does it happen? (Where)", "Which team, system, branch or channel.")
    y -= row_h
    field(c, M, y, half, row_h - 10, "How does it happen? (How)", "What do people see or do when it happens?")
    field(c, M + half + gap, y, half, row_h - 10, "How much? (How much)", "How often, how many, how long.")
    y -= row_h + 10
    field(c, M, y, W - 2 * M, row_h + 10, "What does it cost?", "Time, money, errors, client trust, colleague stress. Use real figures where you have them.")
    y -= row_h
    field(c, M, y, half, row_h - 10, "What evidence do we have?", "Records, counts, observations.")
    field(c, M + half + gap, y, half, row_h - 10, "What do we not know yet?", "Facts to find before we start.")
    y -= row_h + 24
    field(c, M, y, W - 2 * M, row_h + 24, "Our problem statement (two or three sentences)",
          "[Who] experience [what] when [when and where]. It happens [how much], and it costs [cost].")
    footer(c, "Page 1 of 1")
    c.save()


def make_worksheet_pdf(path):
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setTitle("5 Whys worksheet")
    c.setAuthor("Minet Innovation Academy")

    # Page 1: Why table
    header(c, "5 Whys worksheet", "Page 1: the Why table. Each answer becomes the next question.")
    field(c, M, H - 140, W - 2 * M, 54, "Problem statement", "Agree this first, with your team.")
    c.setFillColor(INK)
    c.setFont("Helvetica", 9)
    c.drawString(M, H - 158, "Team: ______________________________________")
    c.drawString(W / 2, H - 158, "Date: ______________    Facilitator: ______________________")
    cols = [("Why question", 120), ("Answer", 140), ("Evidence", 130), ("Possible fix", 125)]
    x0, y = M, H - 176
    c.setFillColor(INK)
    c.rect(x0, y - 22, W - 2 * M, 22, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 10)
    x = x0
    for name, width in cols:
        c.drawString(x + 6, y - 15, name)
        x += width
    y -= 22
    row = 70
    c.setStrokeColor(LINE)
    for i in range(1, 8):
        c.rect(x0, y - row, W - 2 * M, row, stroke=1, fill=0)
        x = x0
        for _, width in cols[:-1]:
            x += width
            c.line(x, y, x, y - row)
        c.setFillColor(GREY)
        c.setFont("Helvetica", 8.5)
        c.drawString(x0 + 6, y - 14, f"Why {i}?" + ("  (add more rows if you need them)" if i == 7 else ""))
        y -= row
    c.setFillColor(GREY)
    c.setFont("Helvetica", 8.5)
    c.drawString(M, y - 14, "Check: read the answers from the bottom up, adding 'therefore'. Does the chain still make sense?")
    footer(c, "Page 1 of 2")
    c.showPage()

    # Page 2: Why Tree
    header(c, "5 Whys worksheet", "Page 2: the Why Tree. Use it when a question has more than one answer.")
    bw, bh = 150, 44

    def box(x, y, label, dashed=True):
        c.setStrokeColor(GREY if dashed else INK)
        c.setDash(3, 3) if dashed else c.setDash()
        c.rect(x, y, bw, bh, stroke=1, fill=0)
        c.setDash()
        c.setFillColor(GREY)
        c.setFont("Helvetica", 8)
        c.drawString(x + 6, y + bh - 12, label)

    def link(x1, y1, x2, y2):
        c.setStrokeColor(GREY)
        c.setLineWidth(1)
        c.line(x1, y1, x2, y2)

    cx = W / 2 - bw / 2
    top_y = H - 150
    box(cx, top_y, "Problem (the top of the tree)", dashed=False)
    lvl1 = H - 250
    xs = [M + 10, cx, W - M - bw - 10]
    for xx in xs:
        link(cx + bw / 2, top_y, xx + bw / 2, lvl1 + bh)
        box(xx, lvl1, "Possible cause (why 1)")
    lvl2 = H - 350
    for xx in xs:
        link(xx + bw / 2, lvl1, xx + bw / 2, lvl2 + bh)
        box(xx, lvl2, "Why 2")
    lvl3 = H - 450
    for xx in xs:
        link(xx + bw / 2, lvl2, xx + bw / 2, lvl3 + bh)
        box(xx, lvl3, "Why 3")
    c.setFillColor(INK)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(M, H - 510, "How to use this page")
    c.setFont("Helvetica", 9)
    tips = [
        "1. Write the problem at the top. Add every possible cause of it on the next row.",
        "2. Use evidence to mark which causes are true. Cross out the ones the evidence rules out.",
        "3. Ask why again for each cause that is true, and keep going down the branch.",
        "4. If two causes must both be present, draw a curved line joining them and write AND.",
        "5. Stop when you reach a cause in the process that your team can change.",
    ]
    ty = H - 526
    for t in tips:
        c.drawString(M, ty, t)
        ty -= 14
    field(c, M, 70, (W - 2 * M - 10) / 2, 90, "Root cause(s) we have found", "In the process, not a person.")
    field(c, M + (W - 2 * M - 10) / 2 + 10, 70, (W - 2 * M - 10) / 2, 90, "Fix that stops it coming back", "Compare it with a quick symptom fix.")
    footer(c, "Page 2 of 2")
    c.save()


# ---------------------------------------------------------------- videos
def make_videos():
    for name, scenes in SCENES.items():
        (MEDIA / f"{name}.scenes.json").write_text(json.dumps({"scenes": scenes}, indent=2), encoding="utf-8")
    video.poster({"kind": "title", "label": "HUMAN-CENTRED DESIGN  |  ASSOCIATE",
                  "heading": "Problem Definition & Root Cause Analysis", "lines": ["About 30 minutes"]},
                 MEDIA / "course-thumbnail.png")
    if not shutil.which("ffmpeg"):
        print("ffmpeg was not found, so the videos were not made. Install it (Windows: "
              "winget install Gyan.FFmpeg), open a new terminal and run this again.")
        return
    for name, scenes in SCENES.items():
        video.render(scenes, MEDIA / f"{name}.mp4")
        print("Wrote", MEDIA / f"{name}.mp4")


if __name__ == "__main__":
    MEDIA.mkdir(parents=True, exist_ok=True)
    make_canvas_pdf(MEDIA / "problem-statement-canvas.pdf")
    make_worksheet_pdf(MEDIA / "five-whys-worksheet.pdf")
    make_videos()
    print("Media is in", MEDIA)
