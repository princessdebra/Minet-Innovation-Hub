"""Make a short silent explainer video (animated text slides) for an Academy lesson.

    python tools/make_course_video.py scenes.json out.mp4 [--poster poster.png]

scenes.json:
{
  "scenes": [
    {"kind": "title", "label": "INNOVATION ACADEMY", "heading": "Course title", "lines": ["Lesson 3"], "secs": 5},
    {"kind": "body",  "label": "STEP 1", "heading": "Short heading", "lines": ["One idea per line."], "secs": 9}
  ]
}

Needs: Pillow (pip install pillow) and ffmpeg on the PATH.
Output: 1280x720, H.264, yuv420p, faststart, no audio. Small enough to upload (a minute is about 350 KB).
Keep lines short. Each line fades in about 1.2 seconds after the one before it.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1280, 720, 20
INK, RED, WHITE, MUTED, SOFT = (15, 23, 42), (226, 26, 34), (255, 255, 255), (148, 163, 184), (226, 232, 240)

FONT_FILES = {
    "Bold": ["Inter-Bold.otf", "Inter-Bold.ttf", "segoeuib.ttf", "arialbd.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf"],
    "SemiBold": ["Inter-SemiBold.otf", "Inter-SemiBold.ttf", "segoeuib.ttf", "arialbd.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf"],
    "Regular": ["Inter-Regular.otf", "Inter-Regular.ttf", "segoeui.ttf", "arial.ttf", "Arial.ttf", "DejaVuSans.ttf"],
}
FONT_DIRS = [
    "/usr/share/fonts/opentype/inter", "/usr/share/fonts/truetype/dejavu", "/Library/Fonts",
    "/System/Library/Fonts/Supplemental", "C:/Windows/Fonts",
]


def font(weight: str, size: int) -> ImageFont.FreeTypeFont:
    for name in FONT_FILES[weight]:
        for folder in FONT_DIRS:
            path = Path(folder) / name
            if path.exists():
                return ImageFont.truetype(str(path), size)
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def find_logo():
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "frontend" / "src" / "assets" / "minet-logo-white.png"
        if candidate.exists():
            return candidate
    return None


LOGO = find_logo()


def wrap(draw, text, fnt, width):
    lines, cur = [], ""
    for word in text.split():
        trial = (cur + " " + word).strip()
        if draw.textlength(trial, font=fnt) <= width:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def text_layer(text, fnt, color, width, gap=10):
    probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    lines = wrap(probe, text, fnt, width)
    step = fnt.size + gap
    img = Image.new("RGBA", (width, max(step, step * len(lines))), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        d.text((0, i * step), line, font=fnt, fill=color)
    return img


def background():
    img = Image.new("RGB", (W, H), INK)
    ImageDraw.Draw(img).rectangle([0, 0, 14, H], fill=RED)
    if LOGO:
        logo = Image.open(LOGO).convert("RGBA")
        logo = logo.resize((int(logo.width * 44 / logo.height), 44))
        img.paste(logo, (W - logo.width - 60, 44), logo)
    return img


def build_scene(scene):
    items, x, width = [], 110, 1060
    label, heading, lines = scene.get("label", ""), scene.get("heading", ""), scene.get("lines", [])
    if scene.get("kind") == "title":
        if label:
            items.append((text_layer(label, font("SemiBold", 28), RED, width), x, 220))
        title = text_layer(heading, font("Bold", 76), WHITE, width, 14)
        items.append((title, x, 270))
        for line in lines:
            items.append((text_layer(line, font("Regular", 32), MUTED, width), x, 270 + title.height + 30))
    else:
        if label:
            items.append((text_layer(label, font("SemiBold", 28), RED, width), x, 150))
        title = text_layer(heading, font("Bold", 54), WHITE, width, 10)
        items.append((title, x, 200))
        y = 200 + title.height + 40
        for line in lines:
            layer = text_layer(line, font("Regular", 36), SOFT, width, 10)
            items.append((layer, x, y))
            y += layer.height + 28
    return items


def render(scenes, out):
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg was not found. Install it and make sure it is on the PATH.")
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-profile:v", "high",
         "-crf", "27", "-preset", "medium", "-movflags", "+faststart", str(out)],
        stdin=subprocess.PIPE)
    total = sum(float(s.get("secs", 8)) for s in scenes) * FPS
    done = 0
    for scene in scenes:
        secs = float(scene.get("secs", 8))
        bg, items = background(), build_scene(scene)
        for frame in range(int(secs * FPS)):
            t, img = frame / FPS, bg.copy()
            for i, (layer, x, y) in enumerate(items):
                alpha = max(0.0, min(1.0, (t - (0.3 + i * 1.2)) / 0.5))
                if alpha <= 0:
                    continue
                shown = layer.copy()
                shown.putalpha(shown.getchannel("A").point(lambda v: int(v * alpha)))
                img.paste(shown, (x, y + int((1 - alpha) * 14)), shown)
            if t > secs - 0.3:
                img = Image.blend(Image.new("RGB", (W, H), INK), img, max(0.0, (secs - t) / 0.3))
            ImageDraw.Draw(img).rectangle([0, H - 6, int(W * done / total), H], fill=RED)
            proc.stdin.write(img.tobytes())
            done += 1
    proc.stdin.close()
    proc.wait()


def poster(scene, out):
    img = background()
    for layer, x, y in build_scene(scene):
        img.paste(layer, (x, y), layer)
    img.save(out)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Make a silent explainer video from a scenes JSON file.")
    parser.add_argument("scenes_json")
    parser.add_argument("out_mp4")
    parser.add_argument("--poster", help="also save the first scene as a PNG (useful as a course thumbnail)")
    opts = parser.parse_args()
    scenes = json.loads(Path(opts.scenes_json).read_text(encoding="utf-8"))["scenes"]
    render(scenes, opts.out_mp4)
    if opts.poster:
        poster(scenes[0], opts.poster)
    print("Wrote", opts.out_mp4)
