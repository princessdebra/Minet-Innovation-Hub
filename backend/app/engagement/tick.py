"""The scheduled engagement job, run by the existing worker every ENGAGEMENT_TICK_SECONDS.

One tick = for every employee: sync their activity log, evaluate each nudge rule from real
data, create notifications (deduplicated), then send any emails that are due.
Idempotent: running it twice in a row creates nothing new.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..engagement_models import ActivityEvent, EmailDelivery, Notification, UserPreferences
from ..lms_models import (Assessment, AssessmentAttempt, Course, CourseModule, Enrollment,
                          Lesson, LessonProgress)
from ..models import Challenge, Idea, User
from . import clock, events, notifications, recommendations, settings as eng_settings, streaks
from .ai import phrase
from .rules import RULES

log = logging.getLogger("minet.engagement.tick")


def _published_lessons(db: Session, course_id: int) -> int:
    return db.scalar(select(func.count(Lesson.id)).join(
        CourseModule, CourseModule.id == Lesson.module_id).where(
        CourseModule.course_id == course_id, Lesson.is_published.is_(True))) or 0


def evaluate_user(db: Session, user: User, cfg: dict, now: datetime) -> list[Notification]:
    events.sync_user(db, user.id)
    prefs = events.get_prefs(db, user.id)
    candidates: list[tuple[str, str, dict, str]] = []
    sched = cfg["schedule"]

    def fire(rule, key, ctx, link):
        # Collected first, created by priority below, so caps favour what matters most.
        candidates.append((rule, key, ctx, link))

    streak = streaks.summary(db, user.id, prefs, cfg, now)
    today = clock.local_date(now, prefs.timezone)
    published = {c.id: c for c in db.scalars(select(Course).where(Course.status == "published"))}
    enrolments = [e for e in db.scalars(select(Enrollment).where(Enrollment.user_id == user.id))
                  if e.course_id in published]

    # --- milestones / thanks first (highest value, always welcome) --------------
    for e in enrolments:
        if e.status == "completed" and e.completed_at and e.completed_at >= now - timedelta(days=14):
            picks = recommendations.top_picks(db, user.id, prefs, cfg, limit=1)
            hint = (f"A good next step: {picks[0]['title']}." if picks
                    else "Explore the Minet Academy for your next course.")
            hint = phrase(db, cfg, purpose="congratulate on a completed course and suggest the next",
                          facts={"completed": published[e.course_id].title,
                                 "next": picks[0]["title"] if picks else None}, fallback=hint)
            fire("milestone.course_completed", f"course_done:{e.course_id}",
                 {"course": published[e.course_id].title, "next_hint": hint},
                 f"/learn/courses/{picks[0]['id']}" if picks else "/learn/courses")
    if streak["enabled"] and streak["state"] == "active_today" and \
            streak["current"] in cfg["streaks"]["milestones"]:
        start = today - timedelta(days=streak["current"] - 1)
        fire("milestone.streak", f"streak:{streak['current']}:{start.isoformat()}",
             {"streak": streak["current"]}, "/learn/my-learning")
    for ev in db.scalars(select(ActivityEvent).where(
            ActivityEvent.user_id == user.id, ActivityEvent.kind == "idea_submitted",
            ActivityEvent.occurred_at >= now - timedelta(days=3))):
        idea = db.get(Idea, ev.ref_id)
        if idea:
            fire("innovation.idea_thanks", f"idea_thanks:{idea.id}", {"idea": idea.title},
                 "/workspace")

    # --- learning nudges -------------------------------------------------------
    for e in enrolments:
        course = published[e.course_id]
        if e.status == "not_started" and e.enrolled_at and e.enrolled_at <= now - timedelta(days=2):
            fire("learning.not_started", f"not_started:{e.course_id}", {"course": course.title},
                 f"/learn/courses/{course.id}")
        if e.status == "in_progress":
            total = _published_lessons(db, e.course_id)
            done = db.scalar(select(func.count(LessonProgress.id)).where(
                LessonProgress.enrollment_id == e.id, LessonProgress.status == "completed")) or 0
            remaining = total - done
            if 1 <= remaining <= 2 and done:
                fire("learning.almost_done", f"almost:{e.course_id}",
                     {"course": course.title, "remaining": remaining,
                      "plural": "" if remaining == 1 else "s"}, f"/learn/courses/{course.id}")
            for row, lesson in db.execute(
                    select(LessonProgress, Lesson).join(Lesson, Lesson.id == LessonProgress.lesson_id)
                    .where(LessonProgress.enrollment_id == e.id,
                           LessonProgress.status == "in_progress",
                           LessonProgress.last_accessed_at <= now - timedelta(hours=24),
                           LessonProgress.last_accessed_at >= now - timedelta(days=14))):
                fire("learning.unfinished_lesson", f"unfinished:{lesson.id}",
                     {"lesson": lesson.title, "course": course.title, "lesson_id": lesson.id},
                     f"/learn/lessons/{lesson.id}")

    # Missed days and re-engagement, keyed to the last learning day so each gap
    # produces each reminder at most once.
    gap, last = streak["days_since_learning"], streak["last_learning_day"]
    if streak["enabled"] and last and gap is not None:
        if gap == sched["missed_day_after_days"] + 1:
            fire("learning.missed_day", f"missed:{last}", {"days": gap}, "/learn/my-learning")
        if sched["reengage_after_days"] <= gap < sched["personalised_email_after_days"]:
            fire("learning.reengage", f"reengage:{last}", {"days": gap}, "/learn/my-learning")
        if gap >= sched["personalised_email_after_days"]:
            picks = recommendations.top_picks(db, user.id, prefs, cfg, limit=3)
            short = sorted(picks, key=lambda p: p.get("estimated_minutes") or 999)
            if short:
                listing = ", ".join(p["title"] for p in short)
                fire("learning.personalised_return", f"return:{last}",
                     {"short_list": listing, "days": gap}, "/learn/my-learning")

    # Refresher after a failed attempt that has not been passed since.
    for attempt, assessment in db.execute(
            select(AssessmentAttempt, Assessment).join(
                Assessment, Assessment.id == AssessmentAttempt.assessment_id)
            .where(AssessmentAttempt.user_id == user.id, AssessmentAttempt.passed.is_(False),
                   AssessmentAttempt.submitted_at >= now - timedelta(days=7))):
        passed_later = db.scalar(select(AssessmentAttempt.id).where(
            AssessmentAttempt.user_id == user.id,
            AssessmentAttempt.assessment_id == assessment.id, AssessmentAttempt.passed.is_(True)))
        course = published.get(assessment.course_id)
        if course and not passed_later:
            fire("learning.refresher", f"refresher:{assessment.id}", {"course": course.title},
                 f"/learn/courses/{course.id}")

    # New courses that match this employee's own learning or interests.
    picks = recommendations.build(db, user.id, prefs, cfg, now)
    for section in picks["sections"]:
        for item in section["items"]:
            course = published.get(item["id"])
            if course and course.published_at and \
                    course.published_at >= now - timedelta(days=7) and \
                    item["signal"] in ("similarity", "interest", "collaborative", "growth"):
                fire("recommendation.new_course", f"new_course:{course.id}",
                     {"course": course.title, "reason": item["reason"]},
                     f"/learn/courses/{course.id}")

    # --- innovation nudges -----------------------------------------------------
    open_challenges = list(db.scalars(select(Challenge).where(Challenge.status == "OPEN", Challenge.approval_status == "Approved")))
    my_idea_challenges = set(db.scalars(select(Idea.challenge_id).where(
        Idea.owner_id == user.id, Idea.challenge_id.is_not(None))))
    for ch in open_challenges:
        if ch.opens_at and now - timedelta(days=sched["new_challenge_window_days"]) <= ch.opens_at <= now:
            fire("innovation.new_challenge", f"new_challenge:{ch.id}", {"challenge": ch.title},
                 f"/explore/{ch.id}")
        if ch.closes_at and now < ch.closes_at <= now + timedelta(days=sched["deadline_reminder_days"]) \
                and ch.id not in my_idea_challenges:
            days_left = max(1, (clock.local_date(ch.closes_at, prefs.timezone) - today).days)
            fire("innovation.deadline", f"deadline:{ch.id}",
                 {"challenge": ch.title, "days_left": days_left,
                  "plural": "" if days_left == 1 else "s", "challenge_id": ch.id},
                 f"/explore/{ch.id}")
    for ev in db.scalars(select(ActivityEvent).where(
            ActivityEvent.user_id == user.id, ActivityEvent.kind == "challenge_viewed",
            ActivityEvent.occurred_at <= now - timedelta(days=2),
            ActivityEvent.occurred_at >= now - timedelta(days=21))):
        ch = db.get(Challenge, ev.ref_id)
        if ch and ch.status == "OPEN" and ch.id not in my_idea_challenges:
            fire("innovation.viewed_no_idea", f"viewed:{ch.id}",
                 {"challenge": ch.title, "challenge_id": ch.id}, f"/explore/{ch.id}")
    last_idea = db.scalar(select(func.max(Idea.submitted_at)).where(Idea.owner_id == user.id))
    quiet = sched["idea_quiet_after_days"]
    if open_challenges and (last_idea is None or last_idea <= now - timedelta(days=quiet)):
        fire("innovation.idea_quiet", f"idea_quiet:{today.toordinal() // quiet}", {},
             "/ideas/new")

    created: list[Notification] = []
    for rule, key, ctx, link in sorted(candidates, key=lambda c: -RULES[c[0]].priority):
        note = notifications.create(db, user=user, prefs=prefs, cfg=cfg, rule_key=rule,
                                    dedupe_key=key, context=ctx, link=link, now=now)
        if note:
            created.append(note)
    return created


def still_relevant(db: Session, note: Notification) -> bool:
    """Re-check a trigger right before its email goes out."""
    ctx = note.context or {}
    since = note.created_at
    learned_since = db.scalar(select(ActivityEvent.id).where(
        ActivityEvent.user_id == note.user_id, ActivityEvent.occurred_at > since,
        ActivityEvent.kind.in_(("lesson_completed", "assessment_passed", "course_completed"))))
    if note.rule in ("learning.missed_day", "learning.reengage", "learning.personalised_return"):
        return learned_since is None
    if note.rule == "learning.unfinished_lesson":
        done = db.scalar(select(LessonProgress.id).join(
            Enrollment, Enrollment.id == LessonProgress.enrollment_id).where(
            Enrollment.user_id == note.user_id, LessonProgress.lesson_id == ctx.get("lesson_id"),
            LessonProgress.status == "completed"))
        return done is None
    if note.rule == "learning.almost_done":
        course_id = int(note.dedupe_key.split(":")[1])
        enrolment = db.scalar(select(Enrollment).where(Enrollment.user_id == note.user_id,
                                                       Enrollment.course_id == course_id))
        return bool(enrolment and enrolment.status != "completed")
    if note.rule in ("innovation.deadline", "innovation.new_challenge"):
        ch_id = ctx.get("challenge_id") or int(note.dedupe_key.split(":")[1])
        ch = db.get(Challenge, ch_id)
        submitted = db.scalar(select(Idea.id).where(Idea.owner_id == note.user_id,
                                                    Idea.challenge_id == ch_id))
        return bool(ch and ch.status == "OPEN" and not submitted and
                    (not ch.closes_at or ch.closes_at > datetime.now()))
    return True


def run(db: Session, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    cfg = eng_settings.get_all(db)
    # Recover deliveries a crashed worker left half-claimed.
    db.execute(update(EmailDelivery).where(
        EmailDelivery.status == "sending",
        EmailDelivery.created_at < now - timedelta(minutes=30)).values(status="scheduled"))
    db.commit()
    created = 0
    for user in db.scalars(select(User)):
        try:
            created += len(evaluate_user(db, user, cfg, now))
        except Exception:
            db.rollback()
            log.exception("Engagement evaluation failed for user %s; continuing.", user.id)
    try:
        from .. import idea_review
        archived = idea_review.archive_stale(db, now)
        if archived:
            log.info("Archived %s idea(s) that waited too long with their owner.", archived)
    except Exception:
        db.rollback()
        log.exception("Archiving stale ideas failed; continuing.")
    sent = notifications.send_due(db, cfg, still_relevant, now)
    log.info("Engagement tick: %s notifications created, emails %s", created, sent)
    return {"notifications_created": created, "emails": sent}


def ensure_prefs_for_all(db: Session) -> None:
    for (uid,) in db.execute(select(User.id).where(
            User.id.not_in(select(UserPreferences.user_id)))):
        events.get_prefs(db, uid)
