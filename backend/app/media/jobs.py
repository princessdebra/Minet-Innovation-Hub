"""Lesson video jobs, run by the existing worker.

  assemble_video  FFmpeg, free, runs on the server. Queued straight away.
  fal_video       fal.ai, potentially billable. Created as `pending_approval` with a cost
                  estimate; only an administrator's approval queues it, and only if it fits
                  the daily spend limit, per-course limit and maximum length. A limit of $0
                  blocks paid generation entirely. Submission happens exactly once: a
                  failure *after* fal accepted the request never re-submits, it only
                  re-polls the same request.
  uploaded_video  An administrator uploaded an MP4 (e.g. made in fal's browser sandbox).

Every finished video is copied into Minet's storage and attached to its lesson as a
`video` block at the top. The interactive lesson content is never replaced.
"""
from __future__ import annotations

import hashlib
import logging
import mimetypes
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from .. import config
from ..lms_services import refresh_durations
from ..integrations import fal_video, gemini_image
from ..quality import llm, quiz_check
from ..lms_models import (ContentBlock, Course, CourseModule, Lesson, MediaAsset, MediaJob)
from ..storage import get_storage
from . import deck, freshness, illustrate, narration, probe
from .assemble import AssemblyError, assemble_lesson

log = logging.getLogger("minet.media.jobs")
SPENDING = ("queued", "processing", "completed")


class MediaRequestError(ValueError):
    pass


# --------------------------------------------------------------------------- helpers --

def lesson_course(db: Session, lesson: Lesson) -> Course:
    return db.get(Course, db.get(CourseModule, lesson.module_id).course_id)


def lesson_position(db: Session, lesson: Lesson, course: Course) -> str:
    ids = list(db.scalars(select(Lesson.id).join(CourseModule, CourseModule.id == Lesson.module_id)
                          .where(CourseModule.course_id == course.id)
                          .order_by(CourseModule.position, Lesson.position)))
    return f"Lesson {ids.index(lesson.id) + 1} of {len(ids)}" if lesson.id in ids else ""


def suggested_prompt(db: Session, lesson: Lesson) -> str:
    from ..importer.sanitize import strip_to_text
    slide = db.scalar(select(ContentBlock).where(
        ContentBlock.lesson_id == lesson.id, ContentBlock.block_type.in_(("rich_text", "slide")))
        .order_by(ContentBlock.position).limit(1))
    text = strip_to_text(((slide.data or {}).get("html") or "") if slide else "")
    points = [ln.strip() for ln in text.split("\n")[1:4] if len(ln.strip()) > 3]
    topic = lesson.title + (f": {'; '.join(points)}" if points else "")
    return (f"A short, realistic educational b-roll clip for a corporate training lesson about "
            f"{topic[:300]}. Modern office in Nairobi, professionals collaborating, natural "
            "light, calm camera movement. No on-screen text, no logos.")


def spent_today(db: Session) -> float:
    start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    return float(db.scalar(select(func.coalesce(func.sum(MediaJob.estimated_cost_usd), 0)).where(
        MediaJob.kind == "fal_video", MediaJob.status.in_(SPENDING),
        MediaJob.approved_at >= start)) or 0)


def check_fal_limits(db: Session, course_id: int, cost: float, seconds: int,
                     exclude_id: int | None = None) -> None:
    s = fal_video.settings()
    if not s["enabled"]:
        raise MediaRequestError("AI video generation is turned off (FAL_VIDEO_ENABLED=false).")
    if not s["configured"]:
        raise MediaRequestError("FAL_API_KEY is not set on the server.")
    if seconds > s["max_seconds"]:
        raise MediaRequestError(f"Clips are limited to {s['max_seconds']} seconds.")
    used = db.scalar(select(func.count(MediaJob.id)).where(
        MediaJob.course_id == course_id, MediaJob.kind == "fal_video",
        MediaJob.status.in_(SPENDING), MediaJob.id != (exclude_id or -1))) or 0
    if used >= s["max_per_course"]:
        raise MediaRequestError(f"This course already has {used} AI clips (limit {s['max_per_course']}).")
    if spent_today(db) + cost > s["daily_limit_usd"] + 1e-9:
        raise MediaRequestError(
            f"Today's AI video budget is ${s['daily_limit_usd']:.2f}; this clip (about "
            f"${cost:.2f}) would exceed it. An administrator can raise FAL_DAILY_SPEND_LIMIT_USD.")


def _store(db: Session, course: Course, lesson: Lesson | None, filename: str, payload: bytes,
           mime: str, user_id: int | None) -> MediaAsset:
    stored = get_storage().save_bytes(f"courses/{course.id}/media", filename, payload,
                                      max_bytes=500 * 1024 * 1024)
    asset = MediaAsset(original_filename=filename, stored_filename=stored.stored_filename,
                       storage_key=stored.storage_key, mime_type=mime, size_bytes=stored.size_bytes,
                       checksum=stored.checksum, kind="video" if mime.startswith("video") else "document",
                       visibility="course", course_id=course.id,
                       lesson_id=lesson.id if lesson else None, uploaded_by_id=user_id)
    db.add(asset)
    db.flush()
    return asset


def attach_video(db: Session, lesson: Lesson, asset: MediaAsset, *, source: str, title: str,
                 captions: MediaAsset | None = None) -> ContentBlock:
    """Put the video at the top of the lesson, replacing an earlier video from the same
    source so re-assembling does not stack copies."""
    for old in db.scalars(select(ContentBlock).where(ContentBlock.lesson_id == lesson.id,
                                                     ContentBlock.block_type == "video")):
        if (old.data or {}).get("video_source") == source:
            db.delete(old)
    db.flush()
    for b in db.scalars(select(ContentBlock).where(ContentBlock.lesson_id == lesson.id)):
        b.position += 1
    data = {"src": f"/api/lms/assets/{asset.id}", "asset_id": asset.id, "video_source": source}
    if captions:
        data.update(captions_src=f"/api/lms/assets/{captions.id}", captions_asset_id=captions.id)
    block = ContentBlock(lesson_id=lesson.id, block_type="video", title=title, position=0,
                         data=data, asset_id=asset.id, needs_review=False)
    db.add(block)
    db.flush()
    return block


# ------------------------------------------------------------------------- creation --

def request_assembly(db: Session, lesson: Lesson, user_id: int | None, *,
                     wait: bool = False) -> MediaJob:
    if not wait and not probe.available():
        raise MediaRequestError("FFmpeg is not installed on the server.")
    # Only a not-yet-started job can be reused: one already building may be using the
    # lesson as it was before the latest edit.
    waiting = db.scalar(select(MediaJob).where(MediaJob.lesson_id == lesson.id,
                                               MediaJob.kind == "assemble_video",
                                               MediaJob.status == "queued"))
    if waiting:
        return _due_now(db, waiting)
    course = lesson_course(db, lesson)
    job = MediaJob(course_id=course.id, lesson_id=lesson.id, kind="assemble_video",
                   provider="ffmpeg", status="queued", message="Queued.",
                   estimated_cost_usd=0.0, requested_by_id=user_id)
    db.add(job)
    db.commit()
    return job


def request_rebuild(db: Session, lesson: Lesson, user_id: int | None, *,
                    wait: bool = False) -> MediaJob:
    """Make the video match the lesson: record the voice again first if the narration
    changed, then assemble. With `wait`, queue it even if the voice or FFmpeg is down
    right now: the worker keeps trying."""
    if not wait and not probe.available():
        raise MediaRequestError("FFmpeg is not installed on the server.")
    if freshness.voice_pending(narration.lesson_blocks(db, lesson.id),
                               freshness.lesson_voice(db, lesson)):
        if not wait and not narration.voice_available():
            raise MediaRequestError("The narration voice is not running, so the new words "
                                    "cannot be recorded. Start it and try again.")
        job = request_renarration(db, lesson, user_id)
        job.params = {"then_video": True}
        db.commit()
        return job
    return request_assembly(db, lesson, user_id, wait=wait)


AUTO_REBUILD_DELAY_SECONDS = 10      # lets a few quick edits land in one rebuild


def auto_rebuild(db: Session, lesson: Lesson, user_id: int | None) -> MediaJob | None:
    """After an edit, bring the video up to date without being asked.

    Only for a lesson that already has a narrated video (one removed on purpose is not
    brought back), or one whose new narration still has to be recorded. If it cannot run
    now (the voice is not running, say) it stays queued and is retried until it works."""
    if not config._flag("AUTO_REBUILD_VIDEOS", True):
        return None
    blocks = narration.lesson_blocks(db, lesson.id)
    voice = freshness.lesson_voice(db, lesson)
    if not freshness.voice_pending(blocks, voice) \
            and not freshness.outdated_reasons(lesson, blocks, voice):
        return None
    job = request_rebuild(db, lesson, user_id, wait=True)
    if job.status == "queued":
        job.next_poll_at = datetime.now() + timedelta(seconds=AUTO_REBUILD_DELAY_SECONDS)
        job.message = "Queued: updating the video with your changes."
        db.commit()
    return job


def _video_jobs(db: Session, lesson_ids: list[int]) -> list[MediaJob]:
    return list(db.scalars(select(MediaJob).where(
        MediaJob.lesson_id.in_(lesson_ids or [-1]),
        MediaJob.kind.in_(("assemble_video", "renarrate")),
        MediaJob.status.in_(("queued", "processing")))))


def is_updating(db: Session, lesson_ids: list[int]) -> set[int]:
    """Lessons whose video or narration is being rebuilt now (not waiting for a retry)."""
    return {j.lesson_id for j in _video_jobs(db, lesson_ids)
            if j.status == "processing" or not attempts_of(j)}


def is_retrying(db: Session, lesson_ids: list[int]) -> set[int]:
    """Lessons whose update failed and is queued to be tried again."""
    return {j.lesson_id for j in _video_jobs(db, lesson_ids)
            if j.status == "queued" and attempts_of(j)} - is_updating(db, lesson_ids)


def request_renarration(db: Session, lesson: Lesson, user_id: int | None) -> MediaJob:
    waiting = db.scalar(select(MediaJob).where(MediaJob.lesson_id == lesson.id,
                                               MediaJob.kind == "renarrate",
                                               MediaJob.status == "queued"))
    if waiting:
        return _due_now(db, waiting)
    course = lesson_course(db, lesson)
    job = MediaJob(course_id=course.id, lesson_id=lesson.id, kind="renarrate",
                   provider="kokoro", model=narration.course_voice(course), status="queued",
                   message="Queued to record the new narration.", estimated_cost_usd=0.0,
                   requested_by_id=user_id)
    db.add(job)
    db.commit()
    return job


def change_course_voice(db: Session, course: Course, user_id: int | None) -> int:
    """Record every narrated lesson of the course again in its chosen voice, then update
    the videos. Returns how many lessons were queued. Queued even if the voice service is
    down: the worker keeps trying."""
    lessons = db.scalars(select(Lesson).join(CourseModule, CourseModule.id == Lesson.module_id)
                         .where(CourseModule.course_id == course.id)
                         .order_by(CourseModule.position, Lesson.position))
    queued = 0
    for lesson in list(lessons):
        blocks = narration.lesson_blocks(db, lesson.id)
        if not freshness.wrong_voice(blocks, narration.course_voice(course)):
            continue
        job = request_renarration(db, lesson, user_id)
        if freshness.built_video(blocks):        # a removed video is not brought back
            job.params = {**(job.params or {}), "then_video": True}
        db.commit()
        queued += 1
    return queued


def _course_job(db: Session, course_id: int, kind: str, provider: str, message: str,
                user_id: int | None) -> MediaJob:
    waiting = db.scalar(select(MediaJob).where(MediaJob.course_id == course_id,
                                               MediaJob.kind == kind,
                                               MediaJob.status == "queued"))
    if waiting:
        return waiting
    job = MediaJob(course_id=course_id, lesson_id=None, kind=kind, provider=provider,
                   model=llm.model() or None, status="queued", message=message,
                   estimated_cost_usd=0.0, requested_by_id=user_id)
    db.add(job)
    db.commit()
    return job


def request_quiz_check(db: Session, course_id: int, user_id: int | None) -> MediaJob:
    if not llm.configured():
        raise MediaRequestError("No review model is configured (REVIEW_AI_BASE_URL, REVIEW_AI_MODEL).")
    return _course_job(db, course_id, "quiz_check", "review",
                       "Queued to check the quiz against your documents.", user_id)


def request_illustration_plan(db: Session, course_id: int, user_id: int | None) -> MediaJob:
    if not llm.configured():
        raise MediaRequestError("No review model is configured (REVIEW_AI_BASE_URL, REVIEW_AI_MODEL).")
    return _course_job(db, course_id, "plan_illustrations", "review",
                       "Queued to find lessons that need a picture.", user_id)


def images_today(db: Session) -> int:
    start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    return db.scalar(select(func.count(MediaJob.id)).where(
        MediaJob.kind == "gemini_image", MediaJob.status.in_(SPENDING),
        MediaJob.approved_at >= start)) or 0


def check_image_limits(db: Session, exclude_id: int | None = None) -> None:
    s = gemini_image.settings()
    if not s["enabled"]:
        raise MediaRequestError("AI pictures are turned off on this server.")
    if not s["configured"]:
        raise MediaRequestError("GEMINI_IMAGE_API_KEY is not set on the server.")
    used = images_today(db)
    if exclude_id:
        row = db.get(MediaJob, exclude_id)
        if row and row.approved_at and row.status in SPENDING:
            used -= 1
    if used >= s["daily_limit"]:
        raise MediaRequestError(
            f"Today's limit is {s['daily_limit']} AI picture(s). An administrator can raise "
            "GEMINI_IMAGE_DAILY_LIMIT.")


def request_image(db: Session, lesson: Lesson, *, prompt: str, caption: str,
                  user_id: int | None) -> MediaJob:
    check_image_limits(db)
    s = gemini_image.settings()
    course = lesson_course(db, lesson)
    fingerprint = hashlib.sha256(f"img|{lesson.id}|{prompt.strip()}".encode()).hexdigest()
    duplicate = db.scalar(select(MediaJob).where(
        MediaJob.fingerprint == fingerprint,
        MediaJob.status.in_(("pending_approval", "queued", "processing"))))
    if duplicate:
        return duplicate
    job = MediaJob(course_id=course.id, lesson_id=lesson.id, kind="gemini_image",
                   provider="gemini", model=s["model"], prompt=prompt.strip(),
                   params={"caption": caption.strip()[:200]}, fingerprint=fingerprint,
                   estimated_cost_usd=s["price_usd"], requested_by_id=user_id,
                   status="pending_approval",
                   message=f"Awaiting approval. Estimated cost ${s['price_usd']:.3f}.")
    db.add(job)
    db.commit()
    return job


def add_image(db: Session, lesson: Lesson, payload: bytes, *, caption: str, source: str,
              user_id: int | None) -> tuple[MediaAsset, ContentBlock]:
    extension, mime = illustrate.validate_image(payload)
    course = lesson_course(db, lesson)
    asset = _store(db, course, lesson, f"illustration-{lesson.id}.{extension}", payload, mime, user_id)
    asset.kind = "image"
    block = illustrate.attach_image(db, lesson, asset, caption=caption, source=source)
    return asset, block


def store_slide_photo(db: Session, lesson: Lesson, payload: bytes, *, filename: str,
                      user_id: int | None) -> MediaAsset:
    """Keep a photo attached in the slide editor. It joins the lesson only when the slides
    are saved (use_slide_photos), so cancelling leaves nothing for learners to see."""
    return store_course_photo(db, lesson_course(db, lesson), lesson, payload, filename=filename,
                              user_id=user_id)


def store_course_photo(db: Session, course: Course, lesson: Lesson | None, payload: bytes, *,
                       filename: str, user_id: int | None) -> MediaAsset:
    """A photo for a slide. Before the lessons exist it belongs to the course only."""
    extension, mime = illustrate.validate_image(payload)
    name = Path(filename or "photo").stem[:150] or "photo"
    asset = _store(db, course, lesson, f"{name}.{extension}", payload, mime, user_id)
    asset.kind = "slide_photo"
    return asset


def use_slide_photos(db: Session, lesson: Lesson, used: set[int]) -> None:
    """Give each newly used slide photo an image block, and remove those no slide shows."""
    blocks = narration.lesson_blocks(db, lesson.id)
    present = set()
    for block in blocks:
        data = block.data or {}
        if data.get("slide_photo") and data.get("asset_id") not in used:
            db.delete(block)
        else:
            present.add(data.get("asset_id"))
    position = max((b.position for b in blocks), default=-1)
    for asset_id in sorted(used - present):
        asset = db.get(MediaAsset, asset_id)
        if not asset or asset.kind != "slide_photo" or asset.lesson_id != lesson.id:
            continue
        position += 1
        caption = Path(asset.original_filename).stem[:200]
        db.add(ContentBlock(
            lesson_id=lesson.id, block_type="image", title="Slide photo", position=position,
            asset_id=asset.id, needs_review=False,
            data={"src": f"/api/lms/assets/{asset.id}", "asset_id": asset.id,
                  "slide_photo": True, "caption": caption, "alt": caption}))
    db.flush()


def request_fal(db: Session, lesson: Lesson, *, prompt: str, seconds: int, resolution: str,
                user_id: int | None) -> MediaJob:
    s = fal_video.settings()
    if resolution not in fal_video.PRICE_PER_SECOND:
        raise MediaRequestError("Choose 480p, 720p or 1080p.")
    course = lesson_course(db, lesson)
    cost = fal_video.estimate_cost(seconds, resolution)
    check_fal_limits(db, course.id, cost, seconds)
    fingerprint = hashlib.sha256(f"{lesson.id}|{prompt.strip()}|{seconds}|{resolution}"
                                 .encode()).hexdigest()
    duplicate = db.scalar(select(MediaJob).where(
        MediaJob.fingerprint == fingerprint,
        MediaJob.status.in_(("pending_approval", "queued", "processing"))))
    if duplicate:
        return duplicate
    job = MediaJob(course_id=course.id, lesson_id=lesson.id, kind="fal_video", provider="fal",
                   model=s["model"], prompt=prompt.strip(), fingerprint=fingerprint,
                   params={"duration": seconds, "resolution": resolution, "aspect_ratio": "16:9",
                           "audio": False},
                   estimated_cost_usd=cost, requested_by_id=user_id,
                   status="pending_approval" if s["require_approval"] else "queued",
                   message=(f"Awaiting approval. Estimated cost ${cost:.2f}."
                            if s["require_approval"] else "Queued."))
    if not s["require_approval"]:
        job.approved_by_id, job.approved_at = user_id, datetime.now()
    db.add(job)
    db.commit()
    return job


def approve(db: Session, job: MediaJob, user_id: int) -> MediaJob:
    if job.status != "pending_approval":
        raise MediaRequestError("Only a request awaiting approval can be approved.")
    if job.kind == "gemini_image":
        check_image_limits(db)
        message = "Approved. Creating the picture."
    else:
        check_fal_limits(db, job.course_id, job.estimated_cost_usd or 0,
                         int((job.params or {}).get("duration") or 5))
        message = "Approved. Sending to fal.ai."
    job.status, job.approved_by_id, job.approved_at = "queued", user_id, datetime.now()
    job.message = message
    db.commit()
    return job


def store_upload(db: Session, lesson: Lesson, tmp_path: Path, filename: str,
                 user_id: int | None) -> MediaJob:
    info = probe.validate_video(tmp_path)
    course = lesson_course(db, lesson)
    mime = mimetypes.guess_type(filename)[0] or "video/mp4"
    asset = _store(db, course, lesson, filename, tmp_path.read_bytes(), mime, user_id)
    block = attach_video(db, lesson, asset, source="upload", title="Lesson video")
    block.data = {**block.data, "duration": round(info.duration, 2)}
    refresh_durations(db, lesson)
    job = MediaJob(course_id=course.id, lesson_id=lesson.id, kind="uploaded_video",
                   provider="upload", status="completed", estimated_cost_usd=0.0,
                   output_asset_id=asset.id, block_id=block.id, requested_by_id=user_id,
                   message=f"Uploaded {info.duration:.0f}s video ({info.width}x{info.height}).",
                   started_at=datetime.now(), finished_at=datetime.now())
    db.add(job)
    db.commit()
    return job


# ------------------------------------------------------------------------- the worker --

def _fail(db: Session, job: MediaJob, message: str) -> None:
    job.status, job.last_error, job.finished_at = "failed", message[:2000], datetime.now()
    job.message = "Failed."
    db.commit()
    log.warning("Media job %s failed: %s", job.id, message)


# A video update that fails (voice service off, FFmpeg trouble, full disk) goes back in
# the queue: after 1, 2, 5, 10 and 30 minutes, then hourly for about a day.
RETRY_DELAYS_SECONDS = (60, 120, 300, 600, 1800)
RETRY_EVERY_SECONDS = 3600
MAX_ATTEMPTS = 30


def attempts_of(job: MediaJob) -> int:
    return int((job.params or {}).get("attempts") or 0)


def _retry_later(db: Session, job: MediaJob, message: str) -> None:
    attempts = attempts_of(job) + 1
    if attempts >= MAX_ATTEMPTS:
        return _fail(db, job, message)
    delay = (RETRY_DELAYS_SECONDS[attempts - 1] if attempts <= len(RETRY_DELAYS_SECONDS)
             else RETRY_EVERY_SECONDS)
    job.params = {**(job.params or {}), "attempts": attempts}
    job.status, job.last_error = "queued", message[:2000]
    job.next_poll_at = datetime.now() + timedelta(seconds=delay)
    job.message = "The video could not be updated yet. It will be tried again automatically."
    db.commit()
    log.warning("Media job %s attempt %s failed, retrying in %ss: %s",
                job.id, attempts, delay, message)


def _due_now(db: Session, job: MediaJob) -> MediaJob:
    """A new edit or a click does not wait for the next scheduled retry."""
    if job.next_poll_at is not None:
        job.next_poll_at = None
        db.commit()
    return job


def _run_assembly(db: Session, job: MediaJob) -> None:
    lesson = db.get(Lesson, job.lesson_id)
    if not lesson:
        return _fail(db, job, "The lesson was deleted.")
    course = lesson_course(db, lesson)
    job.status, job.started_at, job.message = "processing", datetime.now(), "Assembling the video."
    db.commit()
    result = None
    try:
        job.message = "Writing the slides."
        db.commit()
        deck.prepare(db, lesson)
        job.message = "Assembling the video."
        db.commit()
        result = assemble_lesson(db, lesson, course, position=lesson_position(db, lesson, course))
        name = f"lesson-{lesson.id}"
        video = _store(db, course, lesson, f"{name}.mp4", result.mp4_path.read_bytes(),
                       "video/mp4", job.requested_by_id)
        captions = _store(db, course, lesson, f"{name}.vtt", result.vtt.encode("utf-8"),
                          "text/vtt", job.requested_by_id)
        block = attach_video(db, lesson, video, source="ffmpeg", captions=captions,
                             title="Lesson video (narrated slides)")
        block.data = {**block.data, "chapters": result.chapters, "built_from": result.built_from,
                      "covers": result.covers,
                      "duration": round(result.duration, 2)}
        refresh_durations(db, lesson)
        job.output_asset_id, job.caption_asset_id, job.block_id = video.id, captions.id, block.id
        job.status, job.finished_at = "completed", datetime.now()
        job.message = (f"{result.duration:.0f}s video "
                       f"{'with narration' if result.narrated else '(no narration found: silent)'}.")
        db.commit()
    except (AssemblyError, probe.MediaInvalid, OSError) as exc:
        db.rollback()
        _retry_later(db, job, str(exc))
    finally:
        if result:
            result.cleanup()


def _run_renarration(db: Session, job: MediaJob) -> None:
    lesson = db.get(Lesson, job.lesson_id)
    if not lesson:
        return _fail(db, job, "The lesson was deleted.")
    course = lesson_course(db, lesson)
    job.status, job.started_at = "processing", datetime.now()
    job.message = "Recording the narration."
    db.commit()
    try:
        blocks = narration.lesson_blocks(db, lesson.id)
        script = narration.script_block(blocks)
        paragraphs = narration.paragraphs_of(script)
        if not script or not paragraphs:
            return _fail(db, job, "This lesson has no narration script.")
        clips = [b for b in blocks if narration.is_clip(b)]
        spoken = (script.data or {}).get("spoken") or []
        voice = narration.course_voice(course)
        job.model = voice
        reusable: dict[str, int] = {}
        if len(spoken) == len(clips):
            for said, clip in zip(spoken, clips):
                asset_id = (clip.data or {}).get("asset_id")
                if asset_id and narration.clip_voice(clip) == voice \
                        and db.get(MediaAsset, int(asset_id)):
                    reusable[said] = int(asset_id)
        asset_ids, recorded = [], 0
        for number, paragraph in enumerate(paragraphs, start=1):
            if paragraph in reusable:
                asset_ids.append(reusable[paragraph])
                continue
            job.message = f"Recording paragraph {number} of {len(paragraphs)}."
            db.commit()
            payload = narration.synthesize(paragraph, voice)
            asset = _store(db, course, lesson, f"narration-{lesson.id}-{number}.mp3", payload,
                           "audio/mpeg", job.requested_by_id)
            asset.kind = "audio"
            asset_ids.append(asset.id)
            recorded += 1
        # Everything is recorded: swap the clips in one step, where the old ones were.
        db.commit()
        db.expire_all()      # read afresh: the script may have been edited while recording
        blocks = narration.lesson_blocks(db, lesson.id)
        script = narration.script_block(blocks)
        if not script:
            return _fail(db, job, "The narration was removed while it was being recorded.")
        old = [b for b in blocks if narration.is_clip(b)]
        ordered = [b for b in blocks if not narration.is_clip(b)]
        if old:
            index = sum(1 for b in blocks[:blocks.index(old[0])] if not narration.is_clip(b))
        else:
            index = ordered.index(script) + 1
        for b in old:
            db.delete(b)
        new = []
        for n, asset_id in enumerate(asset_ids, start=1):
            block = ContentBlock(
                lesson_id=lesson.id, block_type="audio", position=0, asset_id=asset_id,
                title="Narration audio" if len(asset_ids) == 1 else f"Narration audio {n}",
                data={"narration": True, "asset_id": asset_id, "voice": voice,
                      "src": f"/api/lms/assets/{asset_id}"})
            db.add(block)
            new.append(block)
        for position, block in enumerate(ordered[:index] + new + ordered[index:]):
            block.position = position
        # Keep the latest words; `paragraphs` is only what these clips say. If they differ,
        # the job queued by that later edit records the rest.
        script.data = narration.script_data(narration.paragraphs_of(script), paragraphs,
                                            script.data)
        job.status, job.finished_at = "completed", datetime.now()
        job.message = (f"Recorded {recorded} of {len(paragraphs)} paragraphs "
                       f"({len(paragraphs) - recorded} unchanged).")
        db.flush()
        # Saved in the same commit as the new video job, so a page that is polling never
        # sees a moment with nothing left to do.
        if (job.params or {}).get("then_video"):
            request_assembly(db, lesson, job.requested_by_id)
        db.commit()
    except (narration.NarrationError, OSError, ValueError) as exc:
        db.rollback()
        _retry_later(db, job, str(exc))


def _run_quiz_check(db: Session, job: MediaJob) -> None:
    job.status, job.started_at = "processing", datetime.now()
    db.commit()

    def progress(message: str) -> None:
        job.message = message
        db.commit()

    try:
        counts = quiz_check.check_course(db, job.course_id, progress)
        flagged = sum(counts.get(s, 0) for s in quiz_check.BLOCKING)
        by_eye = counts.get("unverified", 0)
        job.params = {"counts": counts}
        job.status, job.finished_at = "completed", datetime.now()
        job.message = (f"Checked {sum(counts.values())} questions: {flagged} do not match your "
                       f"documents" + (f", {by_eye} to check by eye." if by_eye else "."))
        db.commit()
    except (quiz_check.QuizCheckError, llm.ReviewModelError, OSError, ValueError) as exc:
        db.rollback()
        _fail(db, job, str(exc))


def _run_illustration_plan(db: Session, job: MediaJob) -> None:
    job.status, job.started_at = "processing", datetime.now()
    db.commit()
    lessons = list(db.scalars(select(Lesson).join(CourseModule, CourseModule.id == Lesson.module_id)
                              .where(CourseModule.course_id == job.course_id)
                              .order_by(CourseModule.position, Lesson.position)))
    found, failed = [], 0
    for number, lesson in enumerate(lessons, start=1):
        job.message = f"Reading lesson {number} of {len(lessons)}."
        db.commit()
        if illustrate.has_illustration(db, lesson.id):
            continue
        try:
            idea = illustrate.suggest(db, lesson)
        except llm.ReviewModelError as exc:
            failed += 1
            job.last_error = str(exc)
            continue
        if idea["needed"]:
            found.append({"lesson_id": lesson.id, "title": lesson.title, **idea})
    if lessons and failed == len(lessons):
        return _fail(db, job, job.last_error or "The review model did not answer.")
    job.params = {"suggestions": found, "lessons": len(lessons), "unread": failed}
    job.status, job.finished_at = "completed", datetime.now()
    job.message = (f"{len(found)} of {len(lessons)} lessons would benefit from a picture."
                   + (f" {failed} could not be read." if failed else ""))
    db.commit()


def _run_gemini_image(db: Session, job: MediaJob) -> None:
    lesson = db.get(Lesson, job.lesson_id)
    if not lesson:
        return _fail(db, job, "The lesson was deleted.")
    try:
        check_image_limits(db, exclude_id=job.id)       # re-check when money is spent
        job.status, job.started_at, job.message = "processing", datetime.now(), "Drawing the picture."
        db.commit()
        payload, _mime = gemini_image.generate(job.prompt)
        asset, block = add_image(db, lesson, payload, source="gemini",
                                 caption=(job.params or {}).get("caption", ""),
                                 user_id=job.requested_by_id)
        job.output_asset_id, job.block_id = asset.id, block.id
        job.actual_cost_usd = job.estimated_cost_usd
        job.status, job.finished_at = "completed", datetime.now()
        job.message = "Picture added to the lesson. Check it is accurate."
        db.commit()
        auto_rebuild(db, lesson, job.requested_by_id)
    except (gemini_image.GeminiImageError, MediaRequestError, ValueError, OSError) as exc:
        db.rollback()
        _fail(db, job, str(exc))     # never retried automatically: each call can be billed


def _run_fal(db: Session, job: MediaJob) -> None:
    try:
        client = fal_video.FalClient()
        if not job.request_id:
            # Submit exactly once. Re-check the limits at the moment money would be spent.
            check_fal_limits(db, job.course_id, 0.0, int((job.params or {}).get("duration") or 5),
                             exclude_id=job.id)
            sub = client.submit(job.model, {"prompt": job.prompt, **(job.params or {})})
            job.request_id, job.status_url = sub.request_id, sub.status_url
            job.response_url, job.cancel_url = sub.response_url, sub.cancel_url
            job.status, job.started_at = "processing", datetime.now()
            job.message = "Submitted to fal.ai."
            job.next_poll_at = datetime.now() + timedelta(seconds=15)
            db.commit()
            return
        state = client.status(job.status_url)
        status = state.get("status")
        if status in ("IN_QUEUE", "IN_PROGRESS"):
            job.message = "Waiting in fal.ai's queue." if status == "IN_QUEUE" else "Generating the clip."
            job.next_poll_at = datetime.now() + timedelta(seconds=15)
            db.commit()
            return
        if status != "COMPLETED":
            return _fail(db, job, f"fal.ai reported status {status}: {state.get('error') or ''}")
        result = client.result(job.response_url)
        url = ((result.get("video") or {}).get("url") or "")
        if not url:
            return _fail(db, job, f"fal.ai returned no video: {str(result)[:300]}")
        payload = client.download(url)
        lesson = db.get(Lesson, job.lesson_id)
        course = lesson_course(db, lesson)
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as tmp:
            tmp.write(payload)
        try:
            probe.validate_video(tmp.name, max_seconds=120)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
        asset = _store(db, course, lesson, f"ai-clip-{lesson.id}.mp4", payload, "video/mp4",
                       job.requested_by_id)
        block = attach_video(db, lesson, asset, source="fal", title="AI video clip")
        seconds = float(result.get("duration") or (job.params or {}).get("duration") or 0)
        res = (job.params or {}).get("resolution", "480p")
        job.actual_cost_usd = round(fal_video.PRICE_PER_SECOND.get(res, 0.2) * seconds, 2)
        job.output_asset_id, job.block_id = asset.id, block.id
        job.status, job.finished_at, job.message = "completed", datetime.now(), "Clip added to the lesson."
        db.commit()
    except fal_video.FalError as exc:
        db.rollback()
        if exc.retryable and job.attempt_count < 20:
            job.attempt_count += 1
            job.last_error = str(exc)
            job.next_poll_at = datetime.now() + timedelta(seconds=min(300, 15 * job.attempt_count))
            db.commit()                       # same request is polled again; never re-submitted
        else:
            _fail(db, job, str(exc))
    except (MediaRequestError, probe.MediaInvalid) as exc:
        db.rollback()
        _fail(db, job, str(exc))


def tick(db: Session) -> bool:
    """Advance one due media job. Returns True when one was handled."""
    now = datetime.now()
    job = db.scalar(select(MediaJob).where(
        MediaJob.status.in_(("queued", "processing")),
        (MediaJob.next_poll_at.is_(None)) | (MediaJob.next_poll_at <= now))
        # Recording is the slow part, so it waits its turn behind everything else: each
        # lesson's video is then built as soon as its narration is ready, instead of after
        # the whole course has been recorded.
        .order_by(case((MediaJob.kind == "renarrate", 1), else_=0), MediaJob.id).limit(1))
    if not job:
        return False
    if job.kind == "assemble_video":
        if job.status == "processing":        # a worker died mid-assembly: start again
            job.status = "queued"
        _run_assembly(db, job)
    elif job.kind == "renarrate":
        _run_renarration(db, job)
    elif job.kind == "quiz_check":
        _run_quiz_check(db, job)
    elif job.kind == "plan_illustrations":
        _run_illustration_plan(db, job)
    elif job.kind == "gemini_image":
        if job.status == "processing":     # the worker died mid-call: do not pay twice
            _fail(db, job, "Interrupted while creating the picture. Retry if no picture appeared.")
        else:
            _run_gemini_image(db, job)
    elif job.kind == "fal_video":
        _run_fal(db, job)
    return True
