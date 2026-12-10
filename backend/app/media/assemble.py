"""Assemble a narrated lesson video with FFmpeg. Free: runs entirely on the server.

    intro card (course + lesson) -> slide frame(s) while the narration plays -> summary card

Videos are 1920x1080. How a slide looks is decided by layouts.py from the slide's own data
and the company brand (design.py). With VIDEO_ANIMATION (the default) the parts of a slide
arrive as they are spoken about (see animate.py) and a thin bar shows how far the video has got.

Narration clips are the lesson's own imported audio, in order. Captions come from the
lesson's narration script: one paragraph per clip when they line up (the importer writes
them that way), otherwise spread across the narration by word count. Captions are
returned as WebVTT (a switchable track in the player) and embedded in the MP4 as a
mov_text subtitle stream for downloads. Without narration, slides are shown silently with
captions of their own text.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config
from ..importer.sanitize import strip_to_text
from ..lms_models import ContentBlock, Course, Lesson, MediaAsset
from ..storage import get_storage
from . import animate, deck, design, layouts, visuals
from .design import H, W
from .freshness import signature
from .narration import paragraphs_of, script_block
from .probe import FFMPEG, MediaInvalid, probe

INTRO_S, OUTRO_S = 3.0, 4.0
FONT_DIR = design.FONT_DIR


class AssemblyError(RuntimeError):
    pass


@dataclass
class Assembled:
    mp4_path: Path
    vtt: str
    duration: float
    narrated: bool
    workdir: Path
    chapters: list
    built_from: dict
    covers: list                # ids of the lesson blocks a learner now sees in the video

    def cleanup(self) -> None:
        shutil.rmtree(self.workdir, ignore_errors=True)


def _font(weight: str, size: int):
    return design.font(weight, size)


def _screens(slide: dict) -> list[tuple[str, list, float]]:
    """The screens one narration passage is shown on: (kind, content, share of its time)."""
    points, rows = slide["points"], slide.get("table") or []
    screens: list[tuple[str, list]] = []
    step = deck.POINTS_PER_SCREEN
    for i in range(0, len(points), step):
        screens.append(("points", points[i:i + step]))
    if (rows or slide.get("visual")) and slide.get("picture") and not screens:
        screens.append(("points", []))
    if rows:
        body, per = rows[1:] or [], deck.ROWS_PER_SCREEN - 1
        for i in range(0, max(1, len(body)), per):
            screens.append(("table", [rows[0], *body[i:i + per]]))
    if slide.get("visual"):
        screens.append(("visual", slide["visual"]))
    if not screens:
        screens.append(("points", []))
    weights = [max(30, len(visuals.words(content).split())) if kind == "visual" else
               max(8, len(" ".join(c if kind == "points" else " ".join(c) for c in content).split()))
               for kind, content in screens]
    return [(kind, content, w / sum(weights)) for (kind, content), w in zip(screens, weights)]


def draw_screen(what: str, content, slide: dict, *, title: str, brand: dict, eyebrow: str,
                footer: str, counter: str, secs: float, narration: str = "",
                picture: Path | None = None, first: bool = True, previous: str = ""):
    """(layout, background, layers) for one screen of a slide. The video and the editor's
    preview both come from here, so they cannot differ."""
    look = slide.get("design") or {}
    common = dict(eyebrow=eyebrow, footer=footer, counter=counter, secs=secs, narration=narration)
    if what == "visual":
        layout = layouts.VISUAL_LAYOUT[content["type"]]
        ctx = layouts.make_ctx(layout, brand, look, **common)
        return (layout, *layouts.visual_screen(ctx, title, content))
    if what == "table":
        ctx = layouts.make_ctx("table", brand, look, **common)
        return ("table", *layouts.table(ctx, title, content))
    picture = picture if first else None
    layout = layouts.choose(content, picture=picture, wanted=look.get("layout") or "auto",
                            previous=previous)
    ctx = layouts.make_ctx(layout, brand, look, **common)
    base, layers = layouts.text_screen(layout, ctx, title, content, picture=picture,
                                       subtitle=look.get("subtitle", "") if first else "")
    if picture and layout != "image":       # a chosen layout without room for the picture
        ctx = layouts.make_ctx("image", brand, look, **common)
        base, layers = layouts.image(ctx, title, content, picture, look.get("subtitle", ""))
        layout = "image"
    return layout, base, layers


def narration_parts(narration: str, shares: list[float]) -> list[str]:
    """The part of a passage heard while each of its screens is shown."""
    if len(shares) <= 1:
        return [narration]
    sentences = [x for x in re.split(r"(?<=[.!?])\s+", narration) if x.strip()]
    total = sum(len(x.split()) for x in sentences) or 1
    parts: list[list[str]] = [[] for _ in shares]
    spoken, screen, edge = 0, 0, shares[0]
    for sentence in sentences:
        while screen < len(shares) - 1 and spoken / total >= edge - 1e-9:
            screen += 1
            edge += shares[screen]
        parts[screen].append(sentence)
        spoken += len(sentence.split())
    return [" ".join(p) for p in parts]


def preview(slide: dict, *, course_title: str, lesson_title: str, brand: dict, counter: str = "",
            picture: Path | None = None, previous: str = "") -> tuple[list, str, str]:
    """The finished screens of one slide, drawn exactly as the video draws them:
    (pictures, layout of the last screen, why a chosen layout was not used)."""
    heading = slide["heading"] or lesson_title
    footer = "  •  ".join(x for x in (course_title[:70], brand["footer"]) if x)
    wanted = (slide.get("design") or {}).get("layout")
    images, note, layout = [], "", previous
    for n, (what, content, _) in enumerate(_screens(slide)):
        before = layout
        layout, base, layers = draw_screen(
            what, content, slide, title=heading, brand=brand, eyebrow=lesson_title[:70],
            footer=footer, counter=counter, secs=10, picture=picture, first=n == 0, previous=before)
        images.append(animate.still(base, layers))
        if wanted and what == "points" and layout != wanted and not note:
            name = layouts.TEXT_LAYOUTS[wanted]
            if wanted == "image" and not picture:
                note = "Attach a photo to use the picture layout."
            elif not layouts.fits(wanted, content):
                note = f"These bullet points do not fit the {name} layout, so another one is used."
            else:
                note = f"A slide with a photo uses the picture layout instead of {name}."
    return images, layout, note


def _slide_points(text: str) -> tuple[str, list[str]]:
    lines = [ln.strip(" •-\t") for ln in text.split("\n") if ln.strip(" •-\t")]
    if not lines:
        return "", []
    return lines[0], [ln for ln in lines[1:] if len(ln) > 2][:8]


CAPTION_WORDS = 14


def _phrases(text: str) -> list[str]:
    """Captions of at most CAPTION_WORDS words that end where a sentence or clause does."""
    out: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+", text.strip()):
        words = sentence.split()
        while len(words) > CAPTION_WORDS:
            cut = next((i + 1 for i in range(CAPTION_WORDS - 1, 5, -1)
                        if words[i][-1] in ",;:\u2014"), 0)
            cut = cut or min(CAPTION_WORDS, (len(words) + 1) // 2)
            out.append(" ".join(words[:cut]))
            words = words[cut:]
        if words:
            if out and len(words) <= 4 and len(out[-1].split()) + len(words) <= CAPTION_WORDS:
                out[-1] = f"{out[-1]} {' '.join(words)}"
            else:
                out.append(" ".join(words))
    return out or [""]


def _cues(paragraphs: list[str], clip_durations: list[float], offset: float) -> list[tuple[float, float, str]]:
    """Caption cues timed to the narration, never crossing from one audio clip to the next."""
    cues: list[tuple[float, float, str]] = []

    def spread(text: str, start: float, length: float) -> None:
        chunks = _phrases(text)
        weights = [len(c) + 8 for c in chunks]          # longer captions stay longer
        at = start
        for chunk, weight in zip(chunks, weights):
            until = at + length * weight / sum(weights)
            cues.append((at, until, chunk))
            at = until

    total = sum(clip_durations)
    if paragraphs and len(paragraphs) == len(clip_durations):
        t = offset
        for text, dur in zip(paragraphs, clip_durations):
            spread(text, t, dur)
            t += dur
    elif paragraphs and total:
        counts = [max(1, len(p.split())) for p in paragraphs]
        t = offset
        for text, n in zip(paragraphs, counts):
            length = total * n / sum(counts)
            spread(text, t, length)
            t += length
    return cues


def _ts(seconds: float, sep: str) -> str:
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def _low_priority() -> dict:
    """Video assembly must never starve live course generation: OpenMAIC's narration
    (Kokoro) shares this CPU and gives up on a step after 30 s. Run FFmpeg at
    below-normal priority."""
    import os
    if os.name == "nt":
        return {"creationflags": 0x00004000}          # BELOW_NORMAL_PRIORITY_CLASS
    return {"preexec_fn": lambda: os.nice(10)}


FFMPEG_THREADS = ["-threads", "2"]   # leave cores free for narration and the API


def _run(cmd: list[str], what: str) -> None:
    cmd = [cmd[0], *FFMPEG_THREADS, *cmd[1:]] if cmd and cmd[0] == FFMPEG else cmd
    try:
        subprocess.run(cmd, capture_output=True, check=True, timeout=1800, **_low_priority())
    except subprocess.CalledProcessError as exc:
        tail = (exc.stderr or b"").decode("utf-8", "replace")[-600:]
        raise AssemblyError(f"FFmpeg failed while {what}: {tail}") from exc
    except subprocess.TimeoutExpired as exc:
        raise AssemblyError(f"FFmpeg timed out while {what}.") from exc


def _picture_graph(total: float, accent: str) -> list[str]:
    """FFmpeg options for the video stream: input 0, with a progress bar when animated."""
    if not config.VIDEO_ANIMATION:
        return ["-map", "0:v", "-vf", "fps=25,format=yuv420p"]
    bar = f"color=c=0x{accent[1:]}:s={W}x6:r=25:d={total:.3f}[bar]"
    return ["-filter_complex", f"{bar};[0:v]fps=25[v];[v][bar]overlay=x='-w+w*t/{total:.3f}':y=H-h:"
                               f"eof_action=repeat,fade=t=out:st={max(0.0, total - 0.6):.3f}:d=0.6,"
                               "format=yuv420p[out_v]", "-map", "[out_v]"]


def assemble_lesson(db: Session, lesson: Lesson, course: Course, *, position: str = "") -> Assembled:
    if not FFMPEG:
        raise AssemblyError("FFmpeg is not installed on the server.")
    blocks = list(db.scalars(select(ContentBlock).where(ContentBlock.lesson_id == lesson.id)
                             .order_by(ContentBlock.position)))
    built_from = signature(lesson, blocks)      # what this video is made from
    storage = get_storage()
    work = Path(tempfile.mkdtemp(prefix="minet-video-"))
    try:
        slides = [strip_to_text((b.data or {}).get("html") or (b.data or {}).get("text") or "")
                  for b in blocks if b.block_type in ("rich_text", "slide")]
        slides = [s for s in slides if s.strip()] or [f"{lesson.title}\n{lesson.description or ''}"]
        paragraphs = paragraphs_of(script_block(blocks))

        clips: list[Path] = []
        for b in blocks:
            if b.block_type != "audio":
                continue
            asset = db.get(MediaAsset, (b.data or {}).get("asset_id") or -1)
            if asset and storage.exists(asset.storage_key):
                clips.append(storage.path(asset.storage_key))
        durations: list[float] = []
        for clip in clips:
            try:
                durations.append(probe(clip).duration)
            except MediaInvalid:
                durations.append(0.0)
        clips = [c for c, d in zip(clips, durations) if d > 0]
        durations = [d for d in durations if d > 0]
        narrated = bool(clips)

        pictures: list[tuple[Path, str]] = []
        for b in blocks:
            if b.block_type in ("image", "diagram"):
                asset = db.get(MediaAsset, (b.data or {}).get("asset_id") or -1)
                if asset and asset.mime_type in ("image/png", "image/jpeg", "image/webp") \
                        and storage.exists(asset.storage_key):
                    pictures.append((storage.path(asset.storage_key),
                                     str((b.data or {}).get("caption") or "")))
        pictures = pictures[:4]

        # With a narration script: one slide per passage, each on screen while its own audio
        # clip plays. Without one: the lesson's text and pictures.
        script_slides = deck.current(blocks, lesson.title) if paragraphs else []
        art: dict[int, Path] = {}
        for b in deck.picture_blocks(blocks):
            asset = db.get(MediaAsset, int(b.data["asset_id"]))
            if asset and asset.mime_type in ("image/png", "image/jpeg", "image/webp") \
                    and storage.exists(asset.storage_key):
                art[int(asset.id)] = storage.path(asset.storage_key)
        if script_slides:
            shown = [("deck", i) for i in range(len(script_slides))]
            weights = [max(1, len(p.split())) for p in paragraphs]
        else:
            # Pictures get as long as an average slide and follow the first slide.
            weights = [max(1, len(s.split())) for s in slides]
            average = max(1, round(sum(weights) / len(weights)))
            shown = [("slide", i) for i in range(len(slides))]
            shown[1:1] = [("picture", i) for i in range(len(pictures))]
            weights = [weights[i] if kind == "slide" else average for kind, i in shown]
        if narrated and script_slides and len(durations) == len(shown):
            slide_secs = list(durations)                       # exact: one clip per slide
        elif narrated:
            spoken = sum(durations)
            slide_secs = [spoken * w / sum(weights) for w in weights]
        else:
            slide_secs = [min(30.0, max(6.0, w / 2.5)) for w in weights]
            if not script_slides:
                paragraphs = [slides[i] if kind == "slide" else pictures[i][1] or lesson.title
                              for kind, i in shown]
            durations = slide_secs
        total = INTRO_S + sum(slide_secs) + OUTRO_S

        brand = design.load_brand()
        footer = "  •  ".join(x for x in (course.title[:70], brand["footer"]) if x)
        frames: list[tuple[str, float]] = []
        shown_last = None                           # the picture on screen, to fade from

        def show(prefix: str, base, layers, secs: float, zoom: float = 0.0) -> None:
            nonlocal frames, shown_last
            if config.VIDEO_ANIMATION:
                made, shown_last = animate.sequence(work, prefix, base, layers, secs, shown_last, zoom)
                frames += made
            else:
                animate.save_frame(animate.still(base, layers), work / f"{prefix}.jpg")
                frames.append((f"{prefix}.jpg", secs))

        opening = layouts.make_ctx("cover", brand, eyebrow=course.title[:70], footer=brand["footer"],
                                   secs=INTRO_S)
        show("a0", *layouts.section(opening, lesson.title, kicker=position or "This lesson covers"),
             INTRO_S, zoom=0.018)
        key_points: list[str] = []
        chapters = [{"title": "Intro", "start": 0.0}]
        clock = INTRO_S
        previous_layout = ""
        for i, ((kind, index), secs) in enumerate(zip(shown, slide_secs), start=1):
            start_at = clock
            clock += secs
            eyebrow = lesson.title[:70]
            if kind == "deck":
                # One passage, one or more screens, sharing the time of its audio clip.
                slide = script_slides[index]
                heading = slide["heading"] or lesson.title
                picture = art.get(int(slide.get("picture") or 0))
                screens = _screens(slide)
                heard = narration_parts(slide["for"], [share for _, _, share in screens])
                for n, (what, content, share) in enumerate(screens):
                    previous_layout, base, layers = draw_screen(
                        what, content, slide, title=heading, brand=brand, eyebrow=eyebrow,
                        footer=footer, counter=f"{i} / {len(shown)}" if len(shown) > 1 else "", secs=secs * share,
                        narration=heard[n], picture=picture, first=n == 0, previous=previous_layout)
                    show(f"a{i}-{n}", base, layers, secs * share)
                if heading not in key_points:
                    key_points.append(heading)
                chapters.append({"title": heading[:80], "start": round(start_at, 2)})
                continue
            if kind == "picture":
                heading = "Illustration"
                picture, caption = pictures[index]
                ctx = layouts.make_ctx("image", brand, eyebrow=eyebrow, footer=footer, secs=secs)
                show(f"a{i}", *layouts.image(ctx, caption or lesson.title, [], picture), secs)
            else:
                heading, points = _slide_points(slides[index])
                key_points += points[:2]
                previous_layout, base, layers = draw_screen(
                    "points", points[:5], {}, title=heading or lesson.title, brand=brand,
                    eyebrow=eyebrow, footer=footer, counter="", secs=secs, previous=previous_layout)
                show(f"a{i}", base, layers, secs)
            chapters.append({"title": (heading or lesson.title)[:80], "start": round(start_at, 2)})
        covers: list[int] = []
        if script_slides:
            on_slides = {int(s["picture"]) for s in script_slides if s.get("picture")}
            for b in blocks:
                data = b.data or {}
                if b.block_type in ("rich_text", "slide") and "<a " not in str(data.get("html") or ""):
                    covers.append(b.id)                  # a link cannot be clicked in a video
                elif b.block_type in ("image", "diagram") and int(data.get("asset_id") or 0) in on_slides \
                        and int(data.get("asset_id") or 0) in art:
                    covers.append(b.id)
                elif b.block_type == "unsupported":      # leftover screen text of a widget
                    covers.append(b.id)
        if script_slides and len(key_points) > 6:        # spread across the whole lesson
            key_points = [key_points[round(n * (len(key_points) - 1) / 5)] for n in range(6)]
        closing = layouts.make_ctx("summary", brand, eyebrow="In summary", footer=footer, secs=OUTRO_S)
        closing.narration = ""
        if len(key_points) >= 2:
            recap = layouts.concept(closing, lesson.title, key_points[:6])
        else:
            recap = layouts.section(closing, key_points[0] if key_points else lesson.title,
                                    kicker="In summary")
        # The recap is only on screen for a few seconds: everything is up early.
        for n, layer in enumerate(recap[1]):
            layer.at = min(layer.at, 0.15 + n * 0.12)
            layer.settled, layer.until = None, None
        show("a-end", *recap, OUTRO_S)
        chapters.append({"title": "Summary", "start": round(total - OUTRO_S, 2)})
        listing = "".join(f"file '{name}'\nduration {secs:.3f}\n" for name, secs in frames)
        (work / "frames.txt").write_text(listing + f"file '{frames[-1][0]}'\n", encoding="utf-8")

        cues = _cues(paragraphs, durations, INTRO_S)
        srt = "".join(f"{i}\n{_ts(a, ',')} --> {_ts(b, ',')}\n{t}\n\n" for i, (a, b, t) in enumerate(cues, 1))
        (work / "captions.srt").write_text(srt, encoding="utf-8")
        vtt = "WEBVTT\n\n" + "".join(f"{_ts(a, '.')} --> {_ts(b, '.')}\n{t}\n\n" for a, b, t in cues)

        if narrated:
            inputs, labels = [], []
            for i, clip in enumerate(clips):
                inputs += ["-i", str(clip)]
                labels.append(f"[{i}:a]aresample=24000,aformat=channel_layouts=mono[a{i}]")
            concat = "".join(f"[a{i}]" for i in range(len(clips)))
            graph = ";".join(labels) + f";{concat}concat=n={len(clips)}:v=0:a=1," \
                    f"adelay={int(INTRO_S * 1000)}:all=1,apad=whole_dur={total:.3f}[out]"
            _run([FFMPEG, "-y", *inputs, "-filter_complex", graph, "-map", "[out]",
                  "-ar", "24000", "-ac", "1", str(work / "audio.wav")], "joining the narration")
            audio = ["-i", str(work / "audio.wav")]
        else:
            audio = ["-f", "lavfi", "-t", f"{total:.3f}", "-i", "anullsrc=r=24000:cl=mono"]

        out = work / "lesson.mp4"
        _run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", str(work / "frames.txt"), *audio,
              "-i", str(work / "captions.srt"),
              *_picture_graph(total, brand["accent"]), "-map", "1:a", "-map", "2:s",
              "-c:v", "libx264", "-preset", "veryfast",
              "-tune", "stillimage", "-crf", "23", "-c:a", "aac", "-b:a", "96k",
              "-c:s", "mov_text", "-metadata:s:s:0", "language=eng",
              "-t", f"{total:.3f}", "-movflags", "+faststart", str(out)], "encoding the video")
        return Assembled(mp4_path=out, vtt=vtt, duration=total, narrated=narrated, workdir=work,
                         chapters=chapters, built_from=built_from,
                         covers=covers)
    except Exception:
        shutil.rmtree(work, ignore_errors=True)
        raise

