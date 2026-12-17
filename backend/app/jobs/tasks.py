"""The work a generation job actually does.

Deliberately written as plain functions over a Session so they can be driven by
the bundled polling worker now and by Celery/Dramatiq later without change.

The flow:
    queued -> processing (upload materials, start the run, poll)
           -> generated  (OpenMAIC finished)
           -> importing  -> imported          when structured content is readable
           -> generated  (awaiting export)    when it is not

That last branch is not a failure. OpenMAIC builds its export files in the
browser, so there is no server route to download them; the administrator
uploads the export to /api/lms/admin/courses/{id}/import and the job completes.
"""
from __future__ import annotations

import io
import logging
from datetime import datetime, timedelta
from pathlib import PurePath

from pypdf import PdfReader
from sqlalchemy.orm import Session

from .. import config
from ..importer.maic import MaicFormatError, import_document
from ..importer.media import Fetched, MediaFetchError
from ..importer.report import ImportReport
from ..integrations.material_convert import convert as convert_material
from ..integrations.pdf_text import pdf_text
from ..integrations.openmaic import (OpenMAICAuthError, OpenMAICBusy, OpenMAICClient,
                                     OpenMAICError, OpenMAICNotConfigured)
from ..lms_models import Course, GenerationJob, MediaAsset, SourceMaterial
from ..lms_services import recalculate_course_duration
from ..quality.quiz_check import _extract as extract_text
from ..storage import get_storage

log = logging.getLogger("minet.lms.jobs")

MANUAL_EXPORT_MESSAGE = (
    "Generation finished in OpenMAIC. Minet could not read the structured content "
    "automatically, which is expected for this OpenMAIC build: exports are produced "
    "in the browser. Open the classroom, export it, then upload the export file to "
    "this course to finish the import.")


def _transient_db_error(exc: Exception) -> bool:
    """Deadlocks, serialisation failures and lock timeouts: the database says 'try the transaction again'."""
    from sqlalchemy.exc import OperationalError
    if not isinstance(exc, OperationalError):
        return False
    return getattr(getattr(exc, "orig", None), "sqlstate", None) in ("40P01", "40001", "55P03")


def _retry_import(db: Session, job: GenerationJob, exc: Exception) -> bool:
    """Resume only the import (never a new, paid generation) after a transient error."""
    if job.attempt_count + 1 >= job.max_attempts:
        return False
    job.attempt_count += 1
    job.status = "generated"
    job.step = "import_retry"
    job.claimed_at = None
    job.next_poll_at = datetime.now() + timedelta(seconds=20 * job.attempt_count)
    job.last_error = str(exc)[:2000]
    job.message = (f"Import paused by a temporary database conflict; retrying "
                   f"(attempt {job.attempt_count + 1} of {job.max_attempts}).")
    db.commit()
    log.warning("Job %s import will retry after a transient database error: %s", job.id, exc)
    return True


def _fail(db: Session, job: GenerationJob, message: str, *, retryable: bool) -> None:
    job.attempt_count += 1
    job.last_error = message[:2000]
    if retryable and job.attempt_count < job.max_attempts:
        job.status = "queued"
        job.claimed_at = None
        job.next_poll_at = datetime.now() + timedelta(seconds=30 * job.attempt_count)
        job.message = f"Retrying after an error (attempt {job.attempt_count + 1} of {job.max_attempts})."
        log.warning("Job %s will retry: %s", job.id, message)
    else:
        job.status = "failed"
        job.finished_at = datetime.now()
        job.message = "Generation failed."
        course = db.get(Course, job.course_id)
        if course and course.status == "generating":
            course.status = "draft"
        log.error("Job %s failed: %s", job.id, message)
    db.commit()


MAX_FILES = 5   # OpenMAIC refuses a run with more materialIds than this
MAX_PICTURE_BYTES = 100 * 1024 * 1024   # what OpenMAIC may keep from one material
TOO_BIG = "a material may keep"         # its words when a material is over that


def _upload_materials(db: Session, job: GenerationJob, client: OpenMAICClient) -> list[str]:
    """Push each source document to OpenMAIC, remembering its material id."""
    storage = get_storage()
    material_ids: list[str] = []
    materials = [db.get(SourceMaterial, mid) for mid in (job.material_ids or [])]
    materials = [m for m in materials if m and not m.deleted_at]
    # OpenMAIC takes only MAX_FILES per run: beyond that, the last ones go in as one file.
    together: list = []
    if len(materials) > MAX_FILES:
        materials, together = materials[:MAX_FILES - 1], materials[MAX_FILES - 1:]

    readable = client.material_extensions()
    for material in materials:
        asset = db.get(MediaAsset, material.asset_id)
        if not asset or not storage.exists(asset.storage_key):
            raise OpenMAICError(
                f"Source material {material.id} is missing from storage.", retryable=False)
        suffix = PurePath(asset.original_filename).suffix.lower()
        as_text = _text_instead(asset.original_filename, storage.read_bytes(asset.storage_key))             if suffix == ".pdf" else ""
        if material.openmaic_material_id and suffix in readable and not as_text:
            material_ids.append(material.openmaic_material_id)
            continue
        filename, mime, payload = asset.original_filename, asset.mime_type,             storage.read_bytes(asset.storage_key)
        if as_text:
            # A scan, or a PDF too heavy with pictures: OpenMAIC gets its words only.
            filename, mime = f"{PurePath(filename).stem}.md", "text/markdown"
            payload = f"# {PurePath(filename).stem}\n\n{as_text}".encode("utf-8")
        elif suffix not in readable:
            # OpenMAIC cannot extract this format itself: send Minet's Markdown conversion.
            converted = convert_material(filename, payload)
            if converted is None:
                raise OpenMAICError(
                    f"{filename}: the AI generator reads {', '.join(sorted(readable))} files "
                    "and Minet cannot convert this type. Upload a PDF, Word, PowerPoint, "
                    "Markdown or text version instead.", retryable=False)
            filename, payload = converted
            mime = "text/markdown"
        uploaded = client.upload_material(filename=filename, mime_type=mime, payload=payload)
        material.openmaic_material_id = uploaded.material_id
        material.extraction_status = str(uploaded.extraction)[:40] if uploaded.extraction else None
        material_ids.append(uploaded.material_id)
        db.commit()
        log.info("Job %s uploaded material %s as %s", job.id, material.id, uploaded.material_id)
    if together:
        uploaded = client.upload_material(filename="Further sources.md", mime_type="text/markdown",
                                          payload=_combined(db, together))
        material_ids.append(uploaded.material_id)
        log.info("Job %s uploaded %s further materials as one: %s", job.id, len(together),
                 uploaded.material_id)
    return material_ids


def _text_instead(filename: str, payload: bytes) -> str:
    """The words to send in place of a PDF OpenMAIC cannot take; nothing for an ordinary one."""
    try:
        text, recognised = pdf_text(payload)
        return text if recognised or _picture_bytes(payload) > MAX_PICTURE_BYTES else ""
    except Exception:  # noqa: BLE001 - a damaged or locked PDF goes to OpenMAIC as it is
        log.warning("Could not look inside %s", filename, exc_info=True)
        return ""


def _picture_bytes(payload: bytes) -> int:
    """Roughly how large a PDF's pictures are once unpacked (three bytes a pixel)."""
    seen: set = set()
    total = 0
    for page in PdfReader(io.BytesIO(payload)).pages:
        resources = page.get("/Resources")
        pictures = resources.get_object().get("/XObject") if resources else None
        for ref in (pictures.get_object().values() if pictures else []):
            item = ref.get_object()
            if item.get("/Subtype") == "/Image" and ref.idnum not in seen:
                seen.add(ref.idnum)
                total += int(item["/Width"]) * int(item["/Height"]) * 3
    return total


def _combined(db: Session, materials: list) -> bytes:
    """The text of several source documents as one Markdown file."""
    storage = get_storage()
    parts = []
    for material in materials:
        asset = db.get(MediaAsset, material.asset_id)
        if not asset or not storage.exists(asset.storage_key):
            raise OpenMAICError(f"Source material {material.id} is missing from storage.",
                                retryable=False)
        try:
            text = extract_text(asset.original_filename, storage.read_bytes(asset.storage_key)).strip()
        except Exception:  # noqa: BLE001 - a damaged file is reported like an unreadable one
            text = ""
        if not text:
            raise OpenMAICError(
                f"No text could be read from {asset.original_filename}. Select at most "
                f"{MAX_FILES} sources, or upload a text version of that one.", retryable=False)
        parts.append(f"# {PurePath(asset.original_filename).stem}\n\n{text}")
    return "\n\n---\n\n".join(parts).encode("utf-8")


# Only OpenMAIC's planning step reads the source documents; slides are written from its outline.
SOURCE_RULES = (
    "Use the uploaded source material as the primary source of facts. The slide writers see only your "
    "outline, not the sources, so copy the exact definitions, framework names, categories, figures and "
    "examples each scene needs into its description and key points. Do not add statistics, quotations "
    "or case details that the sources do not contain.")


# The brief is addressed to the generator; learners should not hear it read back to them.
LEARNER_RULES = (
    "These instructions are for you, the course designer. Slides and narration speak to the learner about "
    "the subject: do not tell them how the course was specified, such as what it avoids, its level or "
    "its balance of content. Do not give the presenter a name.")


def _build_requirement(db: Session, job: GenerationJob) -> str:
    """Turn the course brief plus the admin's instructions into one prompt."""
    course = db.get(Course, job.course_id)
    parts = [job.instructions.strip(), LEARNER_RULES]
    if job.material_ids:
        parts.append(SOURCE_RULES)
    if course:
        parts.append(f"Course title: {course.title}.")
        if course.target_audience:
            parts.append(f"Audience: {course.target_audience}.")
        if course.difficulty:
            parts.append(f"Level: {course.difficulty}.")
        objectives = course.objectives or []
        if objectives:
            parts.append("Learning objectives: " + "; ".join(objectives[:10]) + ".")
    return "\n\n".join(p for p in parts if p)[:6000]


def _select_provider(job: GenerationJob, client: OpenMAICClient) -> None:
    """Point OpenMAIC at this job's provider. Xenova = clear the override, i.e. use
    OpenMAIC's untouched server default; Gemini = set the llm slot to Gemini."""
    provider_key = job.ai_provider or "xenova"
    provider = config.OPENMAIC_PROVIDERS.get(provider_key)
    client.select_llm(None if provider_key == "xenova" else provider)
    log.info("Job %s uses OpenMAIC provider %s", job.id, provider_key)


def _resume_run(db: Session, job: GenerationJob, client: OpenMAICClient) -> bool:
    """Carry on with the run this job already has instead of starting again: a paused run
    keeps every scene it finished. False when there is nothing left to carry on with."""
    try:
        view = client.get_job(job.openmaic_job_id)
        if view.status == "failed" and TOO_BIG in (view.error or ""):
            return False          # resuming would read the same file: upload afresh
        if view.status == "failed":                       # paused at the failed step
            _select_provider(job, client)                 # OpenMAIC reads it at every step
            client.retry_run(job.openmaic_job_id)
    except OpenMAICError as exc:
        # 409 on a failed run = "this run can no longer be retried": that one is final.
        if isinstance(exc, OpenMAICBusy) or (exc.retryable and exc.status != 409):
            raise                                         # try again later; keep the run
        log.info("Job %s cannot resume run %s, starting a new one: %s",
                 job.id, job.openmaic_job_id, exc)
        return False
    job.status = "processing"
    job.started_at = datetime.now()
    job.step = "generating"
    job.message = "Resuming the generation where it stopped."
    job.next_poll_at = datetime.now() + timedelta(seconds=config.OPENMAIC_POLL_SECONDS)
    db.commit()
    log.info("Job %s resumed OpenMAIC run %s", job.id, job.openmaic_job_id)
    return True


def start_job(db: Session, job: GenerationJob, client: OpenMAICClient) -> None:
    """Upload materials and ask OpenMAIC to start generating."""
    if job.openmaic_job_id and _resume_run(db, job, client):
        return
    job.status = "processing"
    job.started_at = job.started_at or datetime.now()
    job.step = "uploading"
    job.progress = 5
    job.message = "Uploading source material to OpenMAIC."
    db.commit()

    material_ids = _upload_materials(db, job, client)

    job.step = "submitting"
    job.progress = 15
    job.message = "Asking OpenMAIC to generate the classroom."
    db.commit()

    _select_provider(job, client)

    view = client.start_generation(requirement=_build_requirement(db, job),
                                   material_ids=material_ids)
    job.openmaic_job_id = view.job_id
    job.progress = max(job.progress, view.progress or 0)
    job.step = view.step or "generating"
    job.message = view.message or "Generating."
    job.next_poll_at = datetime.now() + timedelta(seconds=config.OPENMAIC_POLL_SECONDS)
    db.commit()
    log.info("Job %s started OpenMAIC run %s", job.id, view.job_id)


def poll_job(db: Session, job: GenerationJob, client: OpenMAICClient) -> None:
    """Check an in-flight run and act on the result."""
    if job.started_at and (datetime.now() - job.started_at).total_seconds() > \
            config.OPENMAIC_JOB_TIMEOUT_SECONDS:
        _fail(db, job,
              f"The run exceeded the {config.OPENMAIC_JOB_TIMEOUT_SECONDS // 60} minute "
              "timeout and was abandoned.", retryable=False)
        return

    view = client.get_job(job.openmaic_job_id)
    job.step = view.step or job.step
    job.progress = max(job.progress, min(95, view.progress or 0))
    job.message = view.message or job.message
    job.next_poll_at = datetime.now() + timedelta(seconds=config.OPENMAIC_POLL_SECONDS)

    if view.status == "failed":
        db.commit()
        _fail(db, job, view.error or "OpenMAIC reported the run as failed.",
              retryable=bool(view.retryable))
        return

    if not view.done:
        db.commit()
        return

    job.status = "generated"
    job.openmaic_classroom_id = view.classroom_id
    job.openmaic_url = view.classroom_url
    job.progress = 70
    if view.warning:
        job.last_error = f"OpenMAIC warning: {view.warning}"
    if config._flag("AI_OUTPUT_REVIEW", True):
        # Slides are drafted for each topic, then the administrator reviews it all before
        # anything is split into lessons or recorded.
        job.step = "drafting_slides"
        job.message = "Preparing the slides."
        job.next_poll_at = None
        db.commit()
        log.info("Job %s generated classroom %s; drafting slides for review", job.id, view.classroom_id)
        return
    job.message = "Generation finished. Importing content."
    db.commit()
    log.info("Job %s generated classroom %s", job.id, view.classroom_id)
    import_job(db, job, client)


def _ready_for_review(db: Session, job: GenerationJob) -> None:
    job.step = "awaiting_approval"
    job.progress = 70
    job.message = "The AI has finished. Read its output, then create the lessons."
    job.next_poll_at = None
    job.claimed_at = None
    db.commit()


def draft_review(db: Session, job: GenerationJob, client: OpenMAICClient) -> None:
    """Draft the slides of the next topic that has none, so the administrator can review
    them. Never blocks the review: whatever cannot be drafted shows as plain slides."""
    from ..importer.maic import extract_document, scene_paragraphs
    from ..importer.report import ImportReport
    from ..media import deck, narration_edit
    from ..quality import llm
    try:
        extracted = extract_document(client.fetch_classroom_document(job.openmaic_classroom_id),
                                     ImportReport())
    except Exception:  # noqa: BLE001
        log.exception("Job %s: could not read the output to draft slides", job.id)
        return _ready_for_review(db, job)
    topics = dict((job.review or {}).get("topics") or {})
    todo = [n for n in range(1, len(extracted.scenes) + 1) if str(n) not in topics]
    if not todo:
        return _ready_for_review(db, job)
    number = todo[0]
    scene = extracted.scenes[number - 1]
    paragraphs = deck.topic_passages(scene_paragraphs(scene), scene.blocks)
    if config.AI_NARRATION_EDIT and llm.configured():
        course = db.get(Course, job.course_id)
        total = sum(len(p.split()) for s in extracted.scenes for p in scene_paragraphs(s))
        share = narration_edit.factor(total, course.estimated_minutes if course else None)
        try:
            paragraphs = [narration_edit.edit(p, share) for p in paragraphs]
        except Exception:  # noqa: BLE001 -- the review is never blocked
            log.exception("Job %s: narration of topic %s not edited", job.id, number)
    try:
        topics[str(number)] = deck.draft_topic(scene.title, paragraphs, scene.blocks)
    except Exception:  # noqa: BLE001
        log.exception("Job %s: slides for topic %s", job.id, number)
        topics[str(number)] = [deck.basic_slide(p, scene.title) for p in paragraphs]
    job.review = {"topics": topics}
    job.progress = 70 + int(25 * len(topics) / max(1, len(extracted.scenes)))
    job.message = f"Preparing the slides ({len(topics)} of {len(extracted.scenes)})."
    job.next_poll_at = None
    job.claimed_at = None
    db.commit()
    if len(topics) >= len(extracted.scenes):
        _ready_for_review(db, job)


def import_job(db: Session, job: GenerationJob, client: OpenMAICClient) -> None:
    """Try to pull structured content; fall back to asking for the export file."""
    course = db.get(Course, job.course_id)
    if course is None:
        _fail(db, job, "The course was deleted while the job was running.", retryable=False)
        return

    job.status = "importing"
    job.step = "importing"
    job.message = "Reading the generated classroom."
    db.commit()

    document = None
    if job.openmaic_classroom_id:
        try:
            document = client.fetch_classroom_document(job.openmaic_classroom_id)
        except OpenMAICError as exc:
            log.info("Job %s could not read a classroom document: %s", job.id, exc)

    if not document:
        job.status = "generated"
        job.step = "awaiting_export"
        job.progress = 70
        job.message = MANUAL_EXPORT_MESSAGE
        job.import_report = {"source": "none", "needs_review": True,
                             "warnings": [MANUAL_EXPORT_MESSAGE]}
        course.status = "awaiting_review"
        db.commit()
        log.info("Job %s needs a manual export upload", job.id)
        return

    report = ImportReport()

    def asset_source(ref: str) -> Fetched:
        """Download one `ast_...` asset through OpenMAIC's verified asset route."""
        try:
            payload, content_type = client.fetch_asset(ref)
        except OpenMAICAuthError:
            raise                      # credentials are wrong: fail the whole import
        except OpenMAICError as exc:
            raise MediaFetchError(str(exc)) from exc
        return Fetched(payload=payload, content_type=content_type)

    try:
        import_document(db, course, document, source=asset_source,
                        uploaded_by_id=job.requested_by_id, report=report,
                        origin="openmaic_api", plan=job.plan)
    except MaicFormatError as exc:
        db.rollback()
        log.warning("Job %s: the document was not in a recognised shape: %s", job.id, exc)
        job.status = "generated"
        job.step = "awaiting_export"
        job.message = MANUAL_EXPORT_MESSAGE
        job.import_report = {"source": "none", "needs_review": True,
                             "warnings": [f"Document not recognised: {exc}"]}
        course.status = "awaiting_review"
        db.commit()
        return
    except OpenMAICAuthError as exc:
        db.rollback()
        _fail(db, job, str(exc), retryable=False)
        return
    except Exception as exc:  # noqa: BLE001 - never leave a job in limbo
        db.rollback()
        if _transient_db_error(exc) and _retry_import(db, job, exc):
            return
        log.exception("Job %s import failed", job.id)
        _fail(db, job, f"The generated content could not be imported: {exc}", retryable=False)
        return

    if report.already_imported:
        job.status = "imported"
        job.step = "completed"
        job.progress = 100
        job.message = "This classroom was already imported into the course; nothing was added."
        job.import_report = report.to_dict()
        job.finished_at = datetime.now()
        db.commit()
        return

    if report.lessons == 0:
        job.status = "generated"
        job.step = "awaiting_export"
        job.message = MANUAL_EXPORT_MESSAGE
        job.import_report = report.to_dict()
        course.status = "awaiting_review"
        db.commit()
        return

    recalculate_course_duration(db, course)
    course.status = "awaiting_review"
    course.origin = "ai_generated"
    job.status = "imported"
    job.step = "completed"
    job.progress = 100
    job.message = (f"Imported {report.lessons} lessons and {report.blocks} content blocks."
                   + (" Some content needs review." if report.needs_review else ""))
    job.import_report = report.to_dict()
    job.finished_at = datetime.now()
    db.commit()
    log.info("Job %s imported: %s", job.id, job.message)
    _queue_quiz_check(db, course, job.requested_by_id)
    _queue_lesson_videos(db, course, job.requested_by_id)


def _queue_quiz_check(db: Session, course: Course, user_id) -> None:
    """Check the AI quiz against the source documents. Best effort, like the videos."""
    if not config._flag("QUIZ_CHECK_ENABLED", True):
        return
    try:
        from sqlalchemy import select as _select
        from ..lms_models import Assessment
        from ..media import jobs as media_jobs
        from ..quality import llm
        if llm.configured() and db.scalar(_select(Assessment.id).where(
                Assessment.course_id == course.id).limit(1)):
            media_jobs.request_quiz_check(db, course.id, user_id)
    except Exception:  # noqa: BLE001
        db.rollback()
        log.exception("Could not queue the quiz check for course %s", course.id)


def _queue_lesson_videos(db: Session, course: Course, user_id) -> None:
    """Every AI-generated course gets a free narrated video per lesson (FFmpeg, low
    priority). Best effort: a failure here never affects the imported course."""
    if not config._flag("AUTO_ASSEMBLE_VIDEOS", True):
        return
    try:
        from sqlalchemy import select as _select
        from ..lms_models import CourseModule, Lesson
        from ..media import jobs as media_jobs, probe
        if not probe.available():
            return
        lessons = db.scalars(_select(Lesson).join(CourseModule, CourseModule.id == Lesson.module_id)
                             .where(CourseModule.course_id == course.id))
        queued = [media_jobs.request_rebuild(db, lesson, user_id, wait=True)
                  for lesson in list(lessons)]
        log.info("Queued %s lesson videos for course %s", len(queued), course.id)
    except Exception:  # noqa: BLE001
        db.rollback()
        log.exception("Could not queue lesson videos for course %s", course.id)


def advance(db: Session, job: GenerationJob) -> None:
    """Move one job forward by one step. Never raises."""
    try:
        client = OpenMAICClient()
        if job.status == "queued":
            start_job(db, job, client)
        elif job.status == "processing" and job.openmaic_job_id:
            poll_job(db, job, client)
        elif job.status == "processing":
            start_job(db, job, client)
        elif job.status == "generated" and job.step == "drafting_slides":
            draft_review(db, job, client)
        elif job.status == "generated" and job.step not in ("awaiting_export", "awaiting_approval"):
            import_job(db, job, client)
    except OpenMAICBusy as exc:
        # Not the job's fault: wait and try again without burning an attempt.
        job.status = "queued"
        job.claimed_at = None
        job.message = "Waiting for a free generation slot in OpenMAIC."
        job.next_poll_at = datetime.now() + timedelta(seconds=60)
        db.commit()
        log.info("Job %s deferred: %s", job.id, exc)
    except OpenMAICNotConfigured as exc:
        _fail(db, job, str(exc), retryable=False)
    except OpenMAICError as exc:
        _fail(db, job, str(exc), retryable=exc.retryable)
    except Exception as exc:  # noqa: BLE001
        log.exception("Unexpected error advancing job %s", job.id)
        _fail(db, job, f"Unexpected error: {exc}", retryable=False)
