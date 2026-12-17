"""Aggregate engagement metrics for administrators. Never per-employee.

Primary evidence is real activity (lessons, assessments, ideas), not email opens: a
notification counts as *converted* when the employee does a relevant thing within
`limits.conversion_window_hours` after it was created. Opens are not tracked at all.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..engagement_models import (ActivityEvent, EmailDelivery, Notification,
                                 RecommendationEvent, UserPreferences)
from ..lms_models import Enrollment, LessonProgress
from ..models import Challenge, Idea
from . import settings as eng_settings

LEARNING_KINDS = ("lesson_completed", "assessment_passed", "course_completed",
                  "assessment_submitted")


def _pct(part: int, whole: int) -> float | None:
    return round(100 * part / whole, 1) if whole else None


def compute(db: Session, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    cfg = eng_settings.get_all(db)
    qualifying = tuple(cfg["streaks"]["qualifying"])
    window = timedelta(hours=cfg["limits"]["conversion_window_hours"])

    def active(days: int) -> int:
        return db.scalar(select(func.count(func.distinct(ActivityEvent.user_id))).where(
            ActivityEvent.kind.in_(qualifying),
            ActivityEvent.occurred_at >= now - timedelta(days=days))) or 0

    learning_days = db.execute(
        select(ActivityEvent.user_id, func.count(func.distinct(func.date(ActivityEvent.occurred_at))))
        .where(ActivityEvent.kind.in_(qualifying),
               ActivityEvent.occurred_at >= now - timedelta(days=30))
        .group_by(ActivityEvent.user_id)).all()
    enrol_total = db.scalar(select(func.count(Enrollment.id))) or 0
    enrol_done = db.scalar(select(func.count(Enrollment.id)).where(
        Enrollment.status == "completed")) or 0
    lessons_started = db.scalar(select(func.count(LessonProgress.id)).where(
        LessonProgress.started_at.is_not(None))) or 0
    lessons_done = db.scalar(select(func.count(LessonProgress.id)).where(
        LessonProgress.status == "completed")) or 0

    # Return after inactivity: learners whose activity resumed after a gap of 3+ days.
    per_user_days: dict[int, list] = defaultdict(list)
    for uid, day in db.execute(select(ActivityEvent.user_id, func.date(ActivityEvent.occurred_at))
                               .where(ActivityEvent.kind.in_(qualifying)).distinct()):
        per_user_days[uid].append(day)
    returned = sum(1 for days in per_user_days.values()
                   if any((b - a).days >= 3 for a, b in zip(sorted(days), sorted(days)[1:])))

    # --- recommendations ------------------------------------------------------
    rec_rows = db.execute(select(RecommendationEvent.section, RecommendationEvent.event,
                                 func.count(RecommendationEvent.id))
                          .group_by(RecommendationEvent.section, RecommendationEvent.event)).all()
    by_section: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for section, event, count in rec_rows:
        by_section[section][event] += count
    clicks = list(db.execute(select(RecommendationEvent.user_id, RecommendationEvent.item_id,
                                    func.min(RecommendationEvent.created_at))
                             .where(RecommendationEvent.event == "click")
                             .group_by(RecommendationEvent.user_id, RecommendationEvent.item_id)))
    enrolled_from_rec = completed_from_rec = 0
    for uid, course_id, clicked_at in clicks:
        e = db.scalar(select(Enrollment).where(Enrollment.user_id == uid,
                                               Enrollment.course_id == course_id))
        if e and e.enrolled_at and clicked_at - timedelta(minutes=5) <= e.enrolled_at <= clicked_at + timedelta(days=7):
            enrolled_from_rec += 1
            completed_from_rec += int(e.status == "completed")
    impressions = sum(s.get("impression", 0) for s in by_section.values())
    total_clicks = sum(s.get("click", 0) for s in by_section.values())

    # --- notifications: conversion = relevant real activity within the window -----
    notes = list(db.scalars(select(Notification).where(
        Notification.created_at >= now - timedelta(days=90),
        Notification.category != "idea_review")))
    per_rule: dict[str, dict] = defaultdict(lambda: defaultdict(int))
    for n in notes:
        kinds = ("idea_submitted",) if n.category == "innovation" else LEARNING_KINDS
        converted = db.scalar(select(ActivityEvent.id).where(
            ActivityEvent.user_id == n.user_id, ActivityEvent.kind.in_(kinds),
            ActivityEvent.occurred_at > n.created_at,
            ActivityEvent.occurred_at <= n.created_at + window).limit(1)) is not None
        for key in (n.rule, f"{n.rule} [{n.variant}]"):
            row = per_rule[key]
            row["created"] += 1
            row["read"] += int(n.read_at is not None)
            row["clicked"] += int(n.clicked_at is not None)
            row["converted"] += int(converted)
    email = dict(db.execute(select(EmailDelivery.status, func.count(EmailDelivery.id))
                            .group_by(EmailDelivery.status)).all())
    opted_out = db.scalar(select(func.count()).select_from(UserPreferences).where(
        UserPreferences.email_enabled.is_(False))) or 0
    prefs_total = db.scalar(select(func.count()).select_from(UserPreferences)) or 0

    rules_out = []
    for key, row in sorted(per_rule.items()):
        if "[" in key and not cfg["experiments"].get("enabled"):
            continue
        rules_out.append({"rule": key, **row,
                          "read_rate": _pct(row["read"], row["created"]),
                          "click_rate": _pct(row["clicked"], row["created"]),
                          "conversion_rate": _pct(row["converted"], row["created"])})

    # --- innovation -----------------------------------------------------------
    ideas_30 = db.scalar(select(func.count(Idea.id)).where(
        Idea.submitted_at >= now - timedelta(days=30), Idea.is_illustrative.is_(False))) or 0
    challenge_participants = db.scalar(select(func.count(func.distinct(Idea.owner_id))).where(
        Idea.challenge_id.is_not(None), Idea.submitted_at.is_not(None),
        Idea.is_illustrative.is_(False))) or 0
    open_challenges = db.scalar(select(func.count(Challenge.id)).where(
        Challenge.status == "OPEN", Challenge.approval_status == "Approved")) or 0
    innovation_notes = [n for n in notes if n.category == "innovation"
                        and n.rule != "innovation.idea_thanks"]
    ideas_after_nudge = sum(1 for n in innovation_notes if db.scalar(
        select(ActivityEvent.id).where(
            ActivityEvent.user_id == n.user_id, ActivityEvent.kind == "idea_submitted",
            ActivityEvent.occurred_at > n.created_at,
            ActivityEvent.occurred_at <= n.created_at + window).limit(1)))

    return {
        "generated_at": now.isoformat(timespec="seconds"),
        "learning": {
            "daily_active_learners": active(1), "weekly_active_learners": active(7),
            "monthly_active_learners": active(30),
            "avg_learning_days_30d": round(sum(c for _, c in learning_days) / len(learning_days), 1)
            if learning_days else None,
            "course_completion_rate": _pct(enrol_done, enrol_total),
            "lesson_completion_rate": _pct(lessons_done, lessons_started),
            "returned_after_inactivity": returned,
        },
        "recommendations": {
            "impressions": impressions, "clicks": total_clicks,
            "click_through_rate": _pct(total_clicks, impressions),
            "enrolments_from_recommendations": enrolled_from_rec,
            "completions_from_recommendations": completed_from_rec,
            "by_section": [{"section": k, **dict(v),
                            "ctr": _pct(v.get("click", 0), v.get("impression", 0))}
                           for k, v in sorted(by_section.items())],
        },
        "notifications": {
            "created_90d": len(notes),
            "read_rate": _pct(sum(1 for n in notes if n.read_at), len(notes)),
            "click_rate": _pct(sum(1 for n in notes if n.clicked_at), len(notes)),
            "emails": {k: email.get(k, 0) for k in ("scheduled", "sent", "failed", "suppressed")},
            "email_opt_out_rate": _pct(opted_out, prefs_total),
            "by_rule": rules_out,
            "opens_tracked": False,
        },
        "innovation": {
            "ideas_submitted_30d": ideas_30, "challenge_participants": challenge_participants,
            "open_challenges": open_challenges,
            "ideas_within_window_of_innovation_nudge": ideas_after_nudge,
        },
    }
