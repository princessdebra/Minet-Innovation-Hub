"""Lesson videos in Course Studio: FFmpeg assembly (free), fal.ai clips (billable, approved
by a learning administrator), and uploaded videos (e.g. from fal's browser sandbox)."""
from __future__ import annotations

import base64
import io
import shutil
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..activity import record
from ..db import get_db
from ..integrations import fal_video, gemini_image
from ..lms_models import AssessmentQuestion, Course, CourseModule, Lesson, MediaAsset, MediaJob
from ..media import deck, jobs as media
from ..media import assemble, design, freshness, illustrate, narration, probe, refine, visuals
from ..quality import llm
from ..security import require_permission
from ..storage import get_storage, sanitize_filename

router = APIRouter(prefix="/api/lms/admin", tags=["lms-media"])


def _invalid(errors: dict) -> HTTPException:
    return HTTPException(422, {"message": "Please correct the highlighted fields.", "errors": errors})


def _lesson(db: Session, lesson_id: int) -> Lesson:
    lesson = db.get(Lesson, lesson_id)
    if not lesson:
        raise HTTPException(404, "Lesson not found")
    return lesson


def job_payload(job: MediaJob) -> dict:
    return {
        "id": job.id, "course_id": job.course_id, "lesson_id": job.lesson_id, "kind": job.kind,
        "provider": job.provider, "model": job.model, "status": job.status,
        "message": job.message, "prompt": job.prompt, "params": job.params,
        "estimated_cost_usd": job.estimated_cost_usd, "actual_cost_usd": job.actual_cost_usd,
        "last_error": job.last_error, "output_asset_id": job.output_asset_id,
        "video_url": f"/api/lms/assets/{job.output_asset_id}" if job.output_asset_id else None,
        "created_at": job.created_at.isoformat(timespec="seconds") if job.created_at else None,
        "finished_at": job.finished_at.isoformat(timespec="seconds") if job.finished_at else None,
        "suggestions": (job.params or {}).get("suggestions") if job.kind == "plan_illustrations" else None,
    }


@router.get("/media/settings")
def media_settings(db: Session = Depends(get_db), _=Depends(require_permission("course:edit"))):
    fal = fal_video.settings()
    return {
        "ffmpeg": probe.available(),
        "fal": {k: v for k, v in fal.items()},
        "fal_spent_today_usd": round(media.spent_today(db), 2),
        "images": {**gemini_image.settings(), "used_today": media.images_today(db)},
        "review_model": llm.model() if llm.configured() else None,
    }


@router.get("/courses/{course_id}/media-jobs")
def course_media_jobs(course_id: int, db: Session = Depends(get_db),
                      _=Depends(require_permission("course:edit"))):
    rows = db.scalars(select(MediaJob).where(MediaJob.course_id == course_id)
                      .order_by(MediaJob.id.desc()).limit(200))
    jobs = [job_payload(j) for j in rows]
    # A picture suggestion is done with once its lesson has a picture (or is gone).
    lesson_ids = set(db.scalars(select(Lesson.id).join(CourseModule, CourseModule.id == Lesson.module_id)
                                .where(CourseModule.course_id == course_id)))
    open_ids: dict[int, bool] = {}
    for job in jobs:
        if job["suggestions"]:
            for s in job["suggestions"]:
                lid = s["lesson_id"]
                if lid not in open_ids:
                    open_ids[lid] = lid in lesson_ids and not illustrate.has_illustration(db, lid)
            job["suggestions"] = [s for s in job["suggestions"] if open_ids[s["lesson_id"]]]
    return {"jobs": jobs}


@router.get("/lessons/{lesson_id}/media-jobs")
def lesson_media_jobs(lesson_id: int, db: Session = Depends(get_db),
                      _=Depends(require_permission("course:edit"))):
    rows = db.scalars(select(MediaJob).where(MediaJob.lesson_id == lesson_id)
                      .order_by(MediaJob.id.desc()).limit(50))
    return {"jobs": [job_payload(j) for j in rows]}


class NarrationIn(BaseModel):
    text: str = Field(min_length=1, max_length=60000)


@router.put("/lessons/{lesson_id}/narration")
def update_narration(lesson_id: int, payload: NarrationIn, db: Session = Depends(get_db),
                     user=Depends(require_permission("course:edit"))):
    """Save the narration script; the voice and video are then updated automatically."""
    lesson = _lesson(db, lesson_id)
    try:
        narration.save_script(db, lesson, payload.text)
    except narration.NarrationError as exc:
        db.rollback()
        raise _invalid({"text": str(exc)})
    db.commit()
    job = media.auto_rebuild(db, lesson, user.id)
    return {"saved": True, "video_updating": job is not None,
            "video_outdated": freshness.for_lesson(db, lesson)}


class SlideIn(BaseModel):
    heading: str = Field(max_length=200)
    points: list[str] = Field(default_factory=list, max_length=20)
    table: Optional[list[list[str]]] = Field(None, max_length=deck.MAX_ROWS)
    narration: str = Field(max_length=narration.MAX_PARAGRAPH_CHARS)
    visual: Optional[dict] = None
    picture: Optional[int] = None
    design: Optional[dict] = None


class SlidesIn(BaseModel):
    slides: list[SlideIn] = Field(min_length=1, max_length=narration.MAX_PARAGRAPHS)


class VoiceIn(BaseModel):
    voice: str = Field(max_length=40)


@router.get("/voices")
def list_voices(_=Depends(require_permission("course:edit"))):
    return {"voices": [{"id": key, "name": name} for key, name in narration.VOICES.items()]}


@router.put("/courses/{course_id}/voice")
def set_course_voice(course_id: int, payload: VoiceIn, db: Session = Depends(get_db),
                     user=Depends(require_permission("course:edit"))):
    """Choose who narrates the course; lessons in another voice are recorded again."""
    course = db.get(Course, course_id)
    if not course:
        raise HTTPException(404, "Course not found")
    if payload.voice not in narration.VOICES:
        raise _invalid({"voice": "Choose one of the listed voices."})
    course.narrator_voice = payload.voice
    db.commit()
    return {"voice": payload.voice,
            "lessons_queued": media.change_course_voice(db, course, user.id)}


@router.get("/lessons/{lesson_id}/slides")
def get_slides(lesson_id: int, db: Session = Depends(get_db),
               _=Depends(require_permission("course:edit"))):
    """The video's slides, each with what the narrator says while it is shown."""
    lesson = _lesson(db, lesson_id)
    blocks = narration.lesson_blocks(db, lesson.id)
    slides = deck.current(blocks, lesson.title)
    module = db.get(CourseModule, lesson.module_id)
    course = db.get(Course, module.course_id) if module else None
    return {"lesson_title": lesson.title, "course_title": course.title if course else "",
            "slides": [{"heading": s["heading"], "points": s["points"], "narration": s["for"],
                        "table": s.get("table"), "visual": s.get("visual"),
                        "picture": s.get("picture"), "design": s.get("design")} for s in slides],
            "pictures": [{"asset_id": int(b.data["asset_id"]),
                          "caption": b.data.get("caption") or b.title or "Picture",
                          "src": f"/api/lms/assets/{int(b.data['asset_id'])}"}
                         for b in deck.picture_blocks(blocks)]}


class RefineIn(BaseModel):
    instruction: str = Field(min_length=5, max_length=2000)


@router.post("/lessons/{lesson_id}/refine")
def refine_lesson(lesson_id: int, payload: RefineIn, request: Request, db: Session = Depends(get_db),
                  user=Depends(require_permission("course:edit"))):
    """The AI's proposed improvement of one lesson, from an instruction. Nothing is saved:
    keeping it is a normal save of the slides (PUT .../slides)."""
    lesson = _lesson(db, lesson_id)
    module = db.get(CourseModule, lesson.module_id)
    course = db.get(Course, module.course_id) if module else None
    originals = deck.current(narration.lesson_blocks(db, lesson.id), lesson.title)
    try:
        result = refine.propose(lesson.title, course.title if course else "", originals,
                                payload.instruction)
    except refine.RefineError as exc:
        raise HTTPException(502, str(exc))
    record(db, request, user, "admin.lesson_refined",
           f'Asked the AI to improve lesson "{lesson.title}": {payload.instruction[:200]}',
           "lesson", lesson.id)
    db.commit()
    return {"lesson_id": lesson.id, "lesson_title": lesson.title, **result}


@router.post("/lessons/{lesson_id}/slides/photos", status_code=201)
def attach_slide_photo(lesson_id: int, file: UploadFile = File(...),
                       db: Session = Depends(get_db),
                       user=Depends(require_permission("course:edit"))):
    """A photo to put on a slide; it appears in the lesson once the slides are saved."""
    lesson = _lesson(db, lesson_id)
    payload = file.file.read(illustrate.MAX_IMAGE_BYTES + 1)
    try:
        asset = media.store_slide_photo(db, lesson, payload, user_id=user.id,
                                        filename=sanitize_filename(file.filename or "photo"))
    except ValueError as exc:
        db.rollback()
        raise _invalid({"image": str(exc)})
    db.commit()
    return {"asset_id": asset.id, "caption": Path(asset.original_filename).stem,
            "src": f"/api/lms/assets/{asset.id}"}


@router.put("/lessons/{lesson_id}/slides")
def update_slides(lesson_id: int, payload: SlidesIn, db: Session = Depends(get_db),
                  user=Depends(require_permission("course:edit"))):
    """Save the slides and their narration together; the video then updates by itself."""
    lesson = _lesson(db, lesson_id)
    items = [slide.model_dump() for slide in payload.slides]
    for number, item in enumerate(items, start=1):
        item["narration"] = " ".join(item["narration"].split())     # one passage per slide
        if not item["narration"]:
            raise _invalid({"slides": f"Slide {number}: write what the narrator says."})
        if not item["heading"].strip():
            raise _invalid({"slides": f"Slide {number}: add a heading."})
        if len([p for p in item["points"] if p.strip()]) > deck.MAX_POINTS:
            raise _invalid({"slides": f"Slide {number}: use at most {deck.MAX_POINTS} bullet points."})
    try:
        narration.save_script(db, lesson, "\n\n".join(item["narration"] for item in items))
    except narration.NarrationError as exc:
        db.rollback()
        raise _invalid({"slides": str(exc)})
    media.use_slide_photos(db, lesson, {item["picture"] for item in items if item["picture"]})
    deck.save(db, lesson, items)
    db.commit()
    job = media.auto_rebuild(db, lesson, user.id)
    return {"saved": True, "video_updating": job is not None,
            "video_outdated": freshness.for_lesson(db, lesson)}


@router.post("/lessons/{lesson_id}/video/assemble", status_code=202)
def assemble_lesson_video(lesson_id: int, db: Session = Depends(get_db),
                          user=Depends(require_permission("course:edit"))):
    try:
        return job_payload(media.request_rebuild(db, _lesson(db, lesson_id), user.id))
    except media.MediaRequestError as exc:
        raise _invalid({"video": str(exc)})


@router.post("/courses/{course_id}/videos/assemble", status_code=202)
def assemble_course_videos(course_id: int, db: Session = Depends(get_db),
                           user=Depends(require_permission("course:edit"))):
    lessons = list(db.scalars(select(Lesson).join(CourseModule, CourseModule.id == Lesson.module_id)
                              .where(CourseModule.course_id == course_id)
                              .order_by(CourseModule.position, Lesson.position)))
    if not lessons:
        raise _invalid({"video": "This course has no lessons yet."})
    try:
        created = [media.request_rebuild(db, lesson, user.id) for lesson in lessons]
    except media.MediaRequestError as exc:
        raise _invalid({"video": str(exc)})
    return {"queued": len(created), "jobs": [job_payload(j) for j in created]}


@router.get("/lessons/{lesson_id}/video/fal-draft")
def fal_draft(lesson_id: int, db: Session = Depends(get_db),
              _=Depends(require_permission("course:edit"))):
    s = fal_video.settings()
    seconds = min(5, s["max_seconds"])
    return {"prompt": media.suggested_prompt(db, _lesson(db, lesson_id)), "duration": seconds,
            "resolution": s["default_resolution"],
            "estimated_cost_usd": fal_video.estimate_cost(seconds, s["default_resolution"])}


class FalIn(BaseModel):
    prompt: str = Field(min_length=20, max_length=1500)
    duration: int = Field(5, ge=2, le=15)
    resolution: Literal["480p", "720p", "1080p"] = "480p"


@router.post("/lessons/{lesson_id}/video/fal", status_code=202)
def request_fal_video(lesson_id: int, payload: FalIn, db: Session = Depends(get_db),
                      user=Depends(require_permission("course:generate"))):
    try:
        job = media.request_fal(db, _lesson(db, lesson_id), prompt=payload.prompt,
                                seconds=payload.duration, resolution=payload.resolution,
                                user_id=user.id)
    except media.MediaRequestError as exc:
        raise _invalid({"video": str(exc)})
    return job_payload(job)


def _job(db: Session, job_id: int) -> MediaJob:
    job = db.get(MediaJob, job_id)
    if not job:
        raise HTTPException(404, "Video job not found")
    return job


@router.post("/media-jobs/{job_id}/approve")
def approve_media_job(job_id: int, db: Session = Depends(get_db),
                      user=Depends(require_permission("spend:approve"))):   # billable: Super admin only
    try:
        return job_payload(media.approve(db, _job(db, job_id), user.id))
    except media.MediaRequestError as exc:
        raise _invalid({"video": str(exc)})


@router.post("/media-jobs/{job_id}/reject")
def reject_media_job(job_id: int, db: Session = Depends(get_db),
                     _=Depends(require_permission("spend:approve"))):
    job = _job(db, job_id)
    if job.status != "pending_approval":
        raise HTTPException(409, "Only a request awaiting approval can be rejected.")
    job.status, job.message = "rejected", "Rejected; nothing was sent to fal.ai."
    db.commit()
    return job_payload(job)


@router.post("/media-jobs/{job_id}/cancel")
def cancel_media_job(job_id: int, db: Session = Depends(get_db),
                     _=Depends(require_permission("course:generate"))):
    job = _job(db, job_id)
    if job.status not in ("pending_approval", "queued", "processing"):
        raise HTTPException(409, "This job has already finished.")
    if job.kind == "fal_video" and job.cancel_url:
        try:
            fal_video.FalClient().cancel(job.cancel_url)
        except fal_video.FalError:
            pass            # best effort; a clip already in progress may still be billed
    job.status, job.message = "cancelled", "Cancelled."
    db.commit()
    return job_payload(job)


@router.post("/media-jobs/{job_id}/retry")
def retry_media_job(job_id: int, db: Session = Depends(get_db),
                    _=Depends(require_permission("course:generate"))):
    job = _job(db, job_id)
    if job.status != "failed":
        raise HTTPException(409, "Only a failed job can be retried.")
    if job.kind == "gemini_image":          # a new call can be billed: needs approval again
        job.status, job.message = "pending_approval", "Awaiting approval again."
        job.last_error, job.finished_at, job.approved_at = None, None, None
        db.commit()
        return job_payload(job)
    if job.kind == "fal_video" and job.request_id:
        # fal already accepted it: poll the SAME request again, never pay twice.
        job.status, job.message = "processing", "Checking the existing fal.ai request again."
    else:
        job.status, job.message = "queued", "Queued again."
    job.last_error, job.next_poll_at, job.finished_at = None, None, None
    db.commit()
    return job_payload(job)


@router.post("/lessons/{lesson_id}/video/upload", status_code=201)
def upload_lesson_video(lesson_id: int, file: UploadFile = File(...),
                        db: Session = Depends(get_db),
                        user=Depends(require_permission("course:edit"))):
    lesson = _lesson(db, lesson_id)
    filename = sanitize_filename(file.filename or "video.mp4")
    if Path(filename).suffix.lower() not in (".mp4", ".webm", ".mov", ".m4v"):
        raise _invalid({"file": "Upload an MP4, WebM or MOV video."})
    with tempfile.NamedTemporaryFile(suffix=Path(filename).suffix, delete=False) as tmp:
        shutil.copyfileobj(file.file, tmp, length=1024 * 1024)
    try:
        if Path(tmp.name).stat().st_size > 500 * 1024 * 1024:
            raise _invalid({"file": "Videos are limited to 500 MB."})
        job = media.store_upload(db, lesson, Path(tmp.name), filename, user.id)
    except probe.MediaInvalid as exc:
        raise _invalid({"file": str(exc)})
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    return job_payload(job)


# ------------------------------------------------------------- quiz answer check -----

@router.post("/courses/{course_id}/quiz-check", status_code=202)
def check_quiz(course_id: int, db: Session = Depends(get_db),
               user=Depends(require_permission("assessment:manage"))):
    if not db.get(Course, course_id):
        raise HTTPException(404, "Course not found")
    try:
        return job_payload(media.request_quiz_check(db, course_id, user.id))
    except media.MediaRequestError as exc:
        raise _invalid({"quiz": str(exc)})


@router.post("/questions/{question_id}/confirm")
def confirm_question(question_id: int, db: Session = Depends(get_db),
                     user=Depends(require_permission("course:publish"))):
    """An administrator has checked a flagged answer and keeps it as it is."""
    question = db.get(AssessmentQuestion, question_id)
    if not question:
        raise HTTPException(404, "Question not found")
    previous = question.source_check or {}
    question.source_check = {**previous, "status": "confirmed", "was": previous.get("status"),
                             "confirmed_by": user.name,
                             "message": f"Checked and kept by {user.name}."}
    question.reviewed_by_id = user.id
    db.commit()
    return {"id": question.id, "source_check": question.source_check}


# --------------------------------------------------------------- illustrations ------

@router.post("/lessons/{lesson_id}/illustration/suggest")
def suggest_illustration(lesson_id: int, db: Session = Depends(get_db),
                         _=Depends(require_permission("course:edit"))):
    try:
        return illustrate.suggest(db, _lesson(db, lesson_id))
    except llm.ReviewModelError as exc:
        raise _invalid({"image": str(exc)})


@router.post("/courses/{course_id}/illustrations/plan", status_code=202)
def plan_illustrations(course_id: int, db: Session = Depends(get_db),
                       user=Depends(require_permission("course:edit"))):
    if not db.get(Course, course_id):
        raise HTTPException(404, "Course not found")
    try:
        return job_payload(media.request_illustration_plan(db, course_id, user.id))
    except media.MediaRequestError as exc:
        raise _invalid({"image": str(exc)})


class ImageIn(BaseModel):
    prompt: str = Field(min_length=20, max_length=1500)
    caption: str = Field("", max_length=200)


@router.post("/lessons/{lesson_id}/illustration/gemini", status_code=202)
def request_gemini_image(lesson_id: int, payload: ImageIn, db: Session = Depends(get_db),
                         user=Depends(require_permission("course:generate"))):
    try:
        return job_payload(media.request_image(db, _lesson(db, lesson_id), prompt=payload.prompt,
                                               caption=payload.caption, user_id=user.id))
    except media.MediaRequestError as exc:
        raise _invalid({"image": str(exc)})


@router.post("/lessons/{lesson_id}/illustration/upload", status_code=201)
def upload_illustration(lesson_id: int, file: UploadFile = File(...), caption: str = Form(""),
                        db: Session = Depends(get_db),
                        user=Depends(require_permission("course:edit"))):
    lesson = _lesson(db, lesson_id)
    payload = file.file.read(illustrate.MAX_IMAGE_BYTES + 1)
    try:
        asset, block = media.add_image(db, lesson, payload, caption=caption, source="upload",
                                       user_id=user.id)
    except ValueError as exc:
        db.rollback()
        raise _invalid({"image": str(exc)})
    job = MediaJob(course_id=asset.course_id, lesson_id=lesson.id, kind="uploaded_image",
                   provider="upload", status="completed", estimated_cost_usd=0.0,
                   output_asset_id=asset.id, block_id=block.id, requested_by_id=user.id,
                   message="Picture added to the lesson.", started_at=datetime.now(),
                   finished_at=datetime.now())
    db.add(job)
    db.commit()
    media.auto_rebuild(db, lesson, user.id)
    return job_payload(job)


# ---------------------------------------------------------------------------
# slide preview and the company's video style
# ---------------------------------------------------------------------------

class PreviewSlide(BaseModel):
    heading: str = Field("", max_length=200)
    points: list[str] = Field(default_factory=list, max_length=20)
    table: Optional[list[list[str]]] = Field(None, max_length=30)
    visual: Optional[dict] = None
    picture: Optional[int] = None
    design: Optional[dict] = None


class PreviewIn(BaseModel):
    slide: PreviewSlide
    course_title: str = Field("", max_length=300)
    lesson_title: str = Field("", max_length=300)
    counter: str = Field("", max_length=20)
    previous: str = Field("", max_length=20)
    brand: Optional[dict] = None          # to try a style before saving it


@router.post("/slides/preview")
def preview_slide(payload: PreviewIn, db: Session = Depends(get_db),
                  _=Depends(require_permission("course:edit"))):
    """One slide as the video will show it. Nothing is saved."""
    item = payload.slide
    heading, points = deck.clean(item.heading, item.points)
    slide = {"heading": heading, "points": points[:deck.MAX_POINTS],
             "table": deck.clean_table(item.table) or None, "visual": visuals.clean(item.visual),
             "design": visuals.clean_design(item.design)}
    picture = None
    if item.picture:
        asset = db.get(MediaAsset, item.picture)
        storage = get_storage()
        if asset and asset.mime_type in ("image/png", "image/jpeg", "image/webp") \
                and storage.exists(asset.storage_key):
            picture = storage.path(asset.storage_key)
    slide["picture"] = item.picture if picture else None
    stored = design.load_brand()
    brand = design.clean_brand({**stored, **(payload.brand or {}), "logo": stored["logo"]})
    images, layout, note = assemble.preview(
        slide, course_title=payload.course_title, lesson_title=payload.lesson_title, brand=brand,
        counter=payload.counter, picture=picture, previous=payload.previous)
    if item.visual and not slide["visual"]:
        note = "The diagram is not complete yet, so it is not shown."
    screens = []
    for image in images:
        out = io.BytesIO()
        image.resize((960, 540)).save(out, "JPEG", quality=86)
        screens.append("data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode("ascii"))
    return {"screens": screens, "layout": layout, "note": note}


class VideoStyleIn(BaseModel):
    primary: str = Field(max_length=7)
    accent: str = Field(max_length=7)
    secondary: str = Field(max_length=7)
    font: str = Field(max_length=20)
    theme: str = Field(max_length=10)
    footer: str = Field("", max_length=60)


def _style_payload(brand: dict) -> dict:
    return {"brand": brand, "fonts": [{"id": key, "name": name} for key, name in
                                      design.FAMILY_NAMES.items()]}


@router.get("/video-style")
def get_video_style(_=Depends(require_permission("course:edit"))):
    return _style_payload(design.load_brand())


@router.put("/video-style")
def set_video_style(payload: VideoStyleIn, _=Depends(require_permission("course:publish"))):
    """The look of every video built from now on."""
    for key in ("primary", "accent", "secondary"):
        if not design.is_colour(getattr(payload, key)):
            raise _invalid({key: "Use a colour such as #E21A22."})
    return _style_payload(design.save_brand({**payload.model_dump(), "logo": design.load_brand()["logo"]}))


@router.post("/video-style/logo", status_code=201)
def upload_video_logo(file: UploadFile = File(...), _=Depends(require_permission("course:publish"))):
    payload = file.file.read(4 * 1024 * 1024 + 1)
    if len(payload) > 4 * 1024 * 1024:
        raise _invalid({"logo": "The logo must be under 4 MB."})
    try:
        from PIL import Image
        with Image.open(io.BytesIO(payload)) as img:
            img.verify()
            extension = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp"}[img.format]
    except Exception:  # noqa: BLE001 - anything unreadable is refused
        raise _invalid({"logo": "Use a PNG, JPEG or WebP image."})
    design.BRAND_DIR.mkdir(parents=True, exist_ok=True)
    (design.BRAND_DIR / f"logo.{extension}").write_bytes(payload)
    return _style_payload(design.save_brand({**design.load_brand(), "logo": f"logo.{extension}"}))


@router.delete("/video-style/logo")
def remove_video_logo(_=Depends(require_permission("course:publish"))):
    """Back to the Minet logo."""
    return _style_payload(design.save_brand({**design.load_brand(), "logo": ""}))
