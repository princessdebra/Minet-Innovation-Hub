"""Background worker for AI generation jobs.

Run it beside the API:

    cd backend
    .venv\\Scripts\\python -m app.jobs.worker        (Windows)
    .venv/bin/python -m app.jobs.worker             (macOS / Linux)

Jobs are claimed from MySQL with `SELECT ... FOR UPDATE SKIP LOCKED`, so
several workers can run safely without Redis or a broker. The same task
functions move to Celery or Dramatiq unchanged when the deployment justifies
it -- see docs/openmaic-integration-design.md 3.6.
"""
from __future__ import annotations

import logging
import os
import signal
import sys
import time
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.orm import Session

from .. import config
from ..db import SessionLocal
from ..lms_models import JOB_ACTIVE_STATUSES, GenerationJob, MediaJob
from . import tasks

log = logging.getLogger("minet.lms.worker")

CLAIMABLE = ("queued", "processing", "generated")
STALE_CLAIM_MINUTES = 10

_running = True
_skip_locked_supported = True


def _stop(signum, _frame):  # pragma: no cover - signal path
    global _running
    log.info("Signal %s received; finishing the current job then stopping.", signum)
    _running = False


def claim_job(db: Session, only_job_ids: list[int] | None = None) -> GenerationJob | None:
    """Take one job, skipping rows another worker holds. `only_job_ids` is for tests."""
    now = datetime.now()
    stale = now - timedelta(minutes=STALE_CLAIM_MINUTES)
    query = (select(GenerationJob)
             .where(GenerationJob.status.in_(CLAIMABLE),
                    GenerationJob.step.is_distinct_from("awaiting_export"),
                    GenerationJob.step.is_distinct_from("awaiting_approval"),
                    (GenerationJob.next_poll_at.is_(None))
                    | (GenerationJob.next_poll_at <= now),
                    (GenerationJob.claimed_at.is_(None))
                    | (GenerationJob.claimed_at <= stale))
             .order_by(GenerationJob.claimed_at.is_(None).desc(), GenerationJob.id)
             .limit(1))
    if only_job_ids is not None:
        query = query.where(GenerationJob.id.in_(only_job_ids or [-1]))
    global _skip_locked_supported
    job = None
    if _skip_locked_supported:
        try:
            job = db.scalar(query.with_for_update(skip_locked=True))
        except (OperationalError, ProgrammingError):
            # MariaDB (the XAMPP default) and MySQL before 8.0 have no
            # SKIP LOCKED. Fall back to a plain read, which is correct for the
            # single-worker deployment this ships with. Run more than one
            # worker only on MySQL 8+.
            db.rollback()
            _skip_locked_supported = False
            log.warning("This database does not support SELECT ... SKIP LOCKED. "
                        "Falling back to unlocked claims -- run only one worker "
                        "process against it.")
    if job is None and not _skip_locked_supported:
        job = db.scalar(query)
    if job is None:
        db.rollback()
        return None

    # OpenMAIC reads its llm slot at every step, so never start a run on a different
    # provider while another run is in progress: it would switch that run's model.
    if job.status == "queued":
        other = db.scalar(select(GenerationJob).where(
            GenerationJob.status == "processing",          # only runs still calling the model
            GenerationJob.openmaic_job_id.is_not(None), GenerationJob.id != job.id).limit(1))
        if other is not None and (other.ai_provider or "xenova") != (job.ai_provider or "xenova"):
            label = config.OPENMAIC_PROVIDERS.get(other.ai_provider or "xenova", {}).get("label", "another")
            job.message = f"Queued. Waiting for the current {label} generation to finish."
            job.next_poll_at = datetime.now() + timedelta(seconds=30)
            db.commit()
            return None

    running = db.scalar(
        select(GenerationJob)
        .where(GenerationJob.status == "processing",
               GenerationJob.openmaic_job_id.is_not(None),
               GenerationJob.id != job.id)
        .limit(config.OPENMAIC_MAX_ACTIVE_RUNS))
    if job.status == "queued" and not job.openmaic_job_id and running is not None:
        active = db.query(GenerationJob).filter(
            GenerationJob.status == "processing",
            GenerationJob.openmaic_job_id.is_not(None)).count()
        if active >= config.OPENMAIC_MAX_ACTIVE_RUNS:
            job.message = (f"Queued. OpenMAIC allows {config.OPENMAIC_MAX_ACTIVE_RUNS} "
                           "concurrent generations.")
            job.next_poll_at = datetime.now() + timedelta(seconds=30)
            db.commit()
            return None

    job.claimed_at = now
    db.commit()
    return job


def tick(only_job_ids: list[int] | None = None) -> bool:
    """One iteration. Returns True when a job was handled."""
    with SessionLocal() as db:
        job = claim_job(db, only_job_ids)
        if job is None:
            return False
        log.info("Working job %s (course %s, status %s)", job.id, job.course_id, job.status)
        tasks.advance(db, job)
        # The claim only guards this one step. Release it so the next poll happens
        # when next_poll_at says, not after the 10-minute stale-claim timeout.
        job.claimed_at = None
        db.commit()
        return True


def has_work(db: Session) -> bool:
    """Whether anything is being made or waiting to be (not waiting for a person)."""
    media = db.scalar(select(MediaJob.id).where(MediaJob.status.in_(("queued", "processing"))).limit(1))
    generation = db.scalar(select(GenerationJob.id).where(
        GenerationJob.status.in_(CLAIMABLE),
        GenerationJob.step.is_distinct_from("awaiting_export"),
        GenerationJob.step.is_distinct_from("awaiting_approval")).limit(1))
    from ..media import drafts
    return media is not None or generation is not None or drafts.has_work(db)


def keep_awake(busy: bool) -> None:
    """On Windows, stop an idle computer from sleeping while there is work; let it sleep
    again afterwards. Closing the lid or pressing the power button still sleeps it."""
    if sys.platform != "win32" or not config._flag("WORKER_KEEP_AWAKE", True):
        return
    import ctypes
    continuous, system, display = 0x80000000, 0x1, 0x2
    # The screen is held too: a laptop with Modern Standby pauses programs once it is off.
    ctypes.windll.kernel32.SetThreadExecutionState(
        continuous | system | display if busy else continuous)


def run() -> None:  # pragma: no cover - the loop itself
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)-7s %(name)s  %(message)s")
    signal.signal(signal.SIGINT, _stop)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _stop)

    if not config.openmaic_configured():
        log.warning("OPENMAIC_BASE_URL is not set. The worker will run, but every job "
                    "will fail until the integration is configured.")
    log.info("Worker started. Polling every %ss.", config.WORKER_IDLE_SECONDS)
    if config._flag("WORKER_RELEASE_CLAIMS_ON_START", True):
        # Single-worker deployments (the MariaDB default): any claim that exists now was
        # left by a worker that was stopped mid-step. Release it so polling resumes at once
        # instead of after the stale-claim timeout. Set false when running several workers.
        with SessionLocal() as db:
            released = db.query(GenerationJob).filter(GenerationJob.claimed_at.is_not(None)) \
                .update({GenerationJob.claimed_at: None}, synchronize_session=False)
            db.commit()
            if released:
                log.info("Released %s claim(s) left by a previous worker.", released)
    engagement_every = config._int("ENGAGEMENT_TICK_SECONDS", 300)
    next_engagement = time.monotonic()

    while _running:
        try:
            # Scheduled engagement job (streak reminders, nudges, due emails). It is
            # idempotent, so a missed or repeated run is harmless.
            if engagement_every > 0 and time.monotonic() >= next_engagement:
                next_engagement = time.monotonic() + engagement_every
                from ..engagement import tick as engagement_tick
                with SessionLocal() as db:
                    engagement_tick.run(db)
            # Lesson videos (FFmpeg assembly, fal.ai polling) share the same worker.
            from ..media import jobs as media_jobs
            with SessionLocal() as db:
                keep_awake(has_work(db))
            with SessionLocal() as db:
                media_handled = media_jobs.tick(db)
            from ..media import drafts as ai_drafts
            with SessionLocal() as db:
                media_handled = ai_drafts.tick(db) or media_handled
            if not tick() and not media_handled:
                time.sleep(config.WORKER_IDLE_SECONDS)
        except KeyboardInterrupt:
            break
        except Exception:
            log.exception("Worker iteration failed; continuing.")
            time.sleep(config.WORKER_IDLE_SECONDS)
    log.info("Worker stopped.")


if __name__ == "__main__":  # pragma: no cover
    run()
    sys.exit(0)
