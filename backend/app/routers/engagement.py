"""Engagement API: streaks, goals, recommendations, notifications, preferences,
innovation opportunities, and administrator configuration and analytics.

Employee endpoints only ever read or write the *current* user's rows (no user id is
accepted from the client). Admin endpoints require `engagement:manage` or `analytics:view`.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from html import escape
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..db import get_db
from ..engagement.analytics import compute as compute_analytics
from ..engagement import events, recommendations, settings as eng_settings, streaks, tick
from ..engagement.clock import valid_zone
from ..engagement.rules import PLACEHOLDERS, RULES
from ..engagement_models import (ActivityEvent, EmailDelivery, MessageTemplate, Notification,
                                 RecommendationEvent, UserPreferences)
from ..lms_models import Course
from ..models import Challenge, Idea, User
from ..security import get_current_user, require_permission

router = APIRouter(prefix="/api/engagement", tags=["engagement"])
OPTIONAL_CATEGORIES = ("learning", "milestones", "recommendations", "innovation")


def _invalid(errors: dict) -> HTTPException:
    return HTTPException(422, {"message": "Please correct the highlighted fields.",
                               "errors": errors})


def _prefs_payload(p: UserPreferences, cfg: dict) -> dict:
    return {
        "timezone": p.timezone, "reminder_hour": p.reminder_hour,
        "quiet_start_hour": p.quiet_start_hour, "quiet_end_hour": p.quiet_end_hour,
        "email_enabled": p.email_enabled, "in_app_enabled": p.in_app_enabled,
        "categories": {c: (p.categories or {}).get(c, True) for c in OPTIONAL_CATEGORIES},
        "goal_type": p.goal_type, "goal_target": p.goal_target,
        "interests": p.interests or [],
        "goal_options": cfg["goals"]["options"],
        "system": {"email_channel": cfg["channels"]["email"],
                   "in_app_channel": cfg["channels"]["in_app"],
                   "categories": cfg["categories"]},
    }


# ---------------------------------------------------------------------------
# Employee: journey summary, preferences, recommendations
# ---------------------------------------------------------------------------

@router.get("/me")
def my_summary(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    events.sync_user(db, user.id)
    prefs = events.get_prefs(db, user.id)
    cfg = eng_settings.get_all(db)
    unread = db.scalar(select(func.count(Notification.id)).where(
        Notification.user_id == user.id, Notification.in_app.is_(True),
        Notification.read_at.is_(None))) or 0
    recent = list(db.scalars(select(ActivityEvent).where(
        ActivityEvent.user_id == user.id,
        ActivityEvent.kind.in_(("lesson_completed", "course_completed", "assessment_passed",
                                "idea_submitted")))
        .order_by(ActivityEvent.occurred_at.desc()).limit(6)))
    return {
        "name": user.name,
        "streak": streaks.summary(db, user.id, prefs, cfg),
        "unread_notifications": unread,
        "recent_activity": [_activity(db, e) for e in recent],
    }


def _activity(db: Session, e: ActivityEvent) -> dict:
    title, link = None, None
    if e.ref_type == "lesson":
        from ..lms_models import Lesson
        lesson = db.get(Lesson, e.ref_id)
        title, link = (lesson.title if lesson else "A lesson"), f"/learn/lessons/{e.ref_id}"
    elif e.ref_type == "course":
        course = db.get(Course, e.ref_id)
        title, link = (course.title if course else "A course"), f"/learn/courses/{e.ref_id}"
    elif e.ref_type == "assessment":
        from ..lms_models import Assessment
        a = db.get(Assessment, e.ref_id)
        title, link = (a.title if a else "An assessment"), (
            f"/learn/assessments/{e.ref_id}")
    elif e.ref_type == "idea":
        idea = db.get(Idea, e.ref_id)
        title, link = (idea.title if idea else "An idea"), "/workspace"
    return {"kind": e.kind, "title": title, "link": link,
            "occurred_at": e.occurred_at.isoformat(timespec="minutes")}


@router.get("/me/preferences")
def get_preferences(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return _prefs_payload(events.get_prefs(db, user.id), eng_settings.get_all(db))


class PreferencesIn(BaseModel):
    timezone: Optional[str] = None
    reminder_hour: Optional[int] = Field(None, ge=0, le=23)
    quiet_start_hour: Optional[int] = Field(None, ge=0, le=23)
    quiet_end_hour: Optional[int] = Field(None, ge=0, le=23)
    email_enabled: Optional[bool] = None
    in_app_enabled: Optional[bool] = None
    categories: Optional[dict[str, bool]] = None
    goal_type: Optional[Literal["days", "minutes", "lessons"]] = None
    goal_target: Optional[int] = Field(None, ge=1, le=600)
    interests: Optional[list[str]] = None


@router.put("/me/preferences")
def update_preferences(payload: PreferencesIn, db: Session = Depends(get_db),
                       user: User = Depends(get_current_user)):
    prefs = events.get_prefs(db, user.id)
    errors = {}
    if payload.timezone is not None and not valid_zone(payload.timezone):
        errors["timezone"] = "Unknown time zone."
    if payload.categories and set(payload.categories) - set(OPTIONAL_CATEGORIES):
        errors["categories"] = "Unknown notification category."
    if payload.goal_type == "days" and payload.goal_target and payload.goal_target > 7:
        errors["goal_target"] = "A week has 7 days."
    if errors:
        raise _invalid(errors)
    data = payload.model_dump(exclude_unset=True)
    if "categories" in data:
        data["categories"] = {**(prefs.categories or {}), **data["categories"]}
    if "interests" in data:
        data["interests"] = sorted({i.strip()[:60] for i in data["interests"] if i.strip()})[:20]
    for key, value in data.items():
        setattr(prefs, key, value)
    db.commit()
    return _prefs_payload(prefs, eng_settings.get_all(db))


@router.get("/me/recommendations")
def my_recommendations(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    prefs = events.get_prefs(db, user.id)
    data = recommendations.build(db, user.id, prefs, eng_settings.get_all(db))
    data["interest_options"] = sorted({c for (c,) in db.execute(
        select(Course.category).where(Course.status == "published",
                                      Course.category.is_not(None)).distinct())})
    return data


class RecEventIn(BaseModel):
    item_id: int
    section: str = Field(max_length=30)
    event: Literal["impression", "click", "dismiss"]


class RecEventsIn(BaseModel):
    events: list[RecEventIn] = Field(max_length=60)


@router.post("/me/recommendations/events", status_code=204)
def record_rec_events(payload: RecEventsIn, db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    published = set(db.scalars(select(Course.id).where(Course.status == "published")))
    since = datetime.now() - timedelta(hours=12)
    for ev in payload.events:
        if ev.item_id not in published:
            continue
        # One impression per item and section per 12 hours: a re-render is not a new view.
        if ev.event == "impression" and db.scalar(select(RecommendationEvent.id).where(
                RecommendationEvent.user_id == user.id, RecommendationEvent.item_id == ev.item_id,
                RecommendationEvent.section == ev.section,
                RecommendationEvent.event == "impression",
                RecommendationEvent.created_at >= since)):
            continue
        db.add(RecommendationEvent(user_id=user.id, item_type="course", item_id=ev.item_id,
                                   section=ev.section, event=ev.event))
    db.commit()


# ---------------------------------------------------------------------------
# Employee: notifications
# ---------------------------------------------------------------------------

def _note_payload(n: Notification) -> dict:
    return {"id": n.id, "category": n.category, "rule": n.rule, "title": n.title,
            "body": n.body, "link": n.link, "action_label": n.action_label,
            "created_at": n.created_at.isoformat(timespec="seconds"),
            "read": n.read_at is not None}


@router.get("/me/notifications")
def my_notifications(unread_only: bool = False, limit: int = Query(20, ge=1, le=100),
                     db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    q = select(Notification).where(Notification.user_id == user.id, Notification.in_app.is_(True))
    if unread_only:
        q = q.where(Notification.read_at.is_(None))
    items = list(db.scalars(q.order_by(Notification.created_at.desc(),
                                       Notification.id.desc()).limit(limit)))
    unread = db.scalar(select(func.count(Notification.id)).where(
        Notification.user_id == user.id, Notification.in_app.is_(True),
        Notification.read_at.is_(None))) or 0
    return {"unread": unread, "items": [_note_payload(n) for n in items]}


def _mine(db: Session, user: User, note_id: int) -> Notification:
    note = db.get(Notification, note_id)
    if not note or note.user_id != user.id:
        raise HTTPException(404, "Notification not found.")
    return note


@router.post("/me/notifications/{note_id}/read")
def mark_read(note_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    note = _mine(db, user, note_id)
    note.read_at = note.read_at or datetime.now()
    db.commit()
    return _note_payload(note)


@router.post("/me/notifications/{note_id}/click")
def mark_clicked(note_id: int, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    note = _mine(db, user, note_id)
    now = datetime.now()
    note.read_at = note.read_at or now
    note.clicked_at = note.clicked_at or now
    db.commit()
    return _note_payload(note)


@router.post("/me/notifications/read-all")
def mark_all_read(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    result = db.execute(update(Notification).where(
        Notification.user_id == user.id, Notification.read_at.is_(None))
        .values(read_at=datetime.now()))
    db.commit()
    return {"marked": result.rowcount}


@router.get("/unsubscribe/{token}", response_class=HTMLResponse)
def unsubscribe(token: str, db: Session = Depends(get_db)):
    """One-click opt-out of optional emails, from the link in every email. Public."""
    prefs = db.scalar(select(UserPreferences).where(UserPreferences.unsubscribe_token == token))
    if not prefs:
        raise HTTPException(404, "This link is not valid.")
    prefs.email_enabled = False
    db.commit()
    return HTMLResponse(
        "<!doctype html><meta charset=utf-8><title>Unsubscribed</title>"
        "<div style='font-family:Segoe UI,Arial,sans-serif;max-width:480px;margin:60px auto'>"
        "<h2>You will no longer receive optional emails.</h2><p>In-app notifications are "
        "unchanged. You can turn emails back on any time under Notification preferences.</p>"
        f"<p><a href='{escape('/notifications/preferences')}'>Notification preferences</a></p></div>")


# ---------------------------------------------------------------------------
# Employee: innovation opportunities
# ---------------------------------------------------------------------------

@router.get("/me/opportunities")
def my_opportunities(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    now = datetime.now()
    mine = set(db.scalars(select(Idea.challenge_id).where(Idea.owner_id == user.id,
                                                          Idea.challenge_id.is_not(None))))
    my_horizons = set(db.scalars(select(Idea.horizon_id).where(Idea.owner_id == user.id,
                                                               Idea.horizon_id.is_not(None))))
    items = []
    for ch in db.scalars(select(Challenge).where(Challenge.status == "OPEN", Challenge.approval_status == "Approved")
                         .order_by(Challenge.sort_order)):
        if ch.closes_at and ch.closes_at <= now:
            continue
        days_left = (ch.closes_at - now).days if ch.closes_at else None
        if ch.id in mine:
            reason = "You have contributed to this challenge."
        elif days_left is not None and days_left <= 7:
            reason = f"Closes in {max(days_left, 1)} day{'s' if days_left > 1 else ''}."
        elif ch.opens_at and ch.opens_at >= now - timedelta(days=14):
            reason = "Newly opened."
        elif ch.horizon_id in my_horizons:
            reason = "Matches the horizon of ideas you have shared."
        else:
            reason = "Open for ideas."
        rank = (0 if days_left is not None and days_left <= 7 and ch.id not in mine else 1,
                0 if ch.is_featured else 1, days_left if days_left is not None else 999)
        items.append((rank, {"id": ch.id, "title": ch.title, "how_might_we": ch.how_might_we,
                             "closes_at": ch.closes_at.isoformat() if ch.closes_at else None,
                             "days_left": days_left, "participated": ch.id in mine,
                             "is_illustrative": ch.is_illustrative, "reason": reason}))
    items.sort(key=lambda x: x[0])
    last_idea = db.scalar(select(func.max(Idea.submitted_at)).where(Idea.owner_id == user.id))
    ideas = db.scalar(select(func.count(Idea.id)).where(Idea.owner_id == user.id,
                                                        Idea.submitted_at.is_not(None))) or 0
    return {"challenges": [i for _, i in items][:6], "ideas_submitted": ideas,
            "last_idea_at": last_idea.isoformat() if last_idea else None,
            "challenges_participated": len(mine)}


@router.post("/challenges/{challenge_id}/view", status_code=204)
def challenge_viewed(challenge_id: int, db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    if not db.scalar(select(Challenge.id).where(Challenge.id == challenge_id,
                                                Challenge.approval_status == "Approved")):
        raise HTTPException(404, "Challenge not found.")
    # One view event per challenge per user: enough for the "still thinking?" nudge.
    events.record(db, user.id, "challenge_viewed", "challenge", challenge_id)


# ---------------------------------------------------------------------------
# Administrators
# ---------------------------------------------------------------------------

@router.get("/admin/settings")
def admin_settings(db: Session = Depends(get_db),
                   _=Depends(require_permission("engagement:manage"))):
    from ..engagement import ai, email as mailer
    return {
        "settings": eng_settings.get_all(db),
        "rules": [{"key": r.key, "category": r.category, "priority": r.priority,
                   "email": r.email, "essential": r.essential,
                   "cooldown_hours": r.cooldown_hours} for r in RULES.values()],
        "qualifying_choices": list(eng_settings.QUALIFYING_CHOICES),
        "email_provider": mailer.provider_name(),
        "ai_configured": ai.configured(),
    }


@router.put("/admin/settings/{key}")
def admin_update_setting(key: str, value: dict, db: Session = Depends(get_db),
                         user: User = Depends(require_permission("engagement:manage"))):
    try:
        return {"key": key, "value": eng_settings.put(db, key, value, user_id=user.id)}
    except eng_settings.SettingsError as exc:
        raise _invalid({key: str(exc)})


@router.get("/admin/templates")
def admin_templates(db: Session = Depends(get_db),
                    _=Depends(require_permission("engagement:manage"))):
    overrides = {t.rule: t for t in db.scalars(select(MessageTemplate))}
    out = []
    for rule in RULES.values():
        t = overrides.get(rule.key)
        out.append({"rule": rule.key, "category": rule.category, "customised": t is not None,
                    "enabled": t.enabled if t else True,
                    "title": t.title if t else rule.title, "body": t.body if t else rule.body,
                    "body_b": t.body_b if t else None,
                    "email_subject": (t.email_subject if t and t.email_subject
                                      else rule.email_subject),
                    "default": {"title": rule.title, "body": rule.body,
                                "email_subject": rule.email_subject}})
    return {"templates": out, "placeholders": list(PLACEHOLDERS)}


class TemplateIn(BaseModel):
    enabled: bool = True
    title: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=3, max_length=1000)
    body_b: Optional[str] = Field(None, max_length=1000)
    email_subject: Optional[str] = Field(None, max_length=200)


@router.put("/admin/templates/{rule}")
def admin_update_template(rule: str, payload: TemplateIn, db: Session = Depends(get_db),
                          _=Depends(require_permission("engagement:manage"))):
    if rule not in RULES:
        raise HTTPException(404, "Unknown rule.")
    row = db.get(MessageTemplate, rule) or MessageTemplate(rule=rule)
    for key, value in payload.model_dump().items():
        setattr(row, key, value.strip() if isinstance(value, str) else value)
    if not row.body_b:
        row.body_b = None
    db.add(row)
    db.commit()
    return admin_templates(db)


@router.delete("/admin/templates/{rule}")
def admin_reset_template(rule: str, db: Session = Depends(get_db),
                         _=Depends(require_permission("engagement:manage"))):
    row = db.get(MessageTemplate, rule)
    if row:
        db.delete(row)
        db.commit()
    return admin_templates(db)


@router.get("/admin/analytics")
def admin_analytics(db: Session = Depends(get_db),
                    _=Depends(require_permission("analytics:view"))):
    return compute_analytics(db)


@router.post("/admin/run")
def admin_run_now(db: Session = Depends(get_db),
                  _=Depends(require_permission("engagement:manage"))):
    """Run one engagement tick now (the worker also runs it on its schedule)."""
    return tick.run(db)


@router.post("/admin/test-email")
def admin_test_email(all_messages: bool = Query(False, alias="all"),
                     db: Session = Depends(get_db),
                     user: User = Depends(require_permission("engagement:manage"))):
    """Send sample email to the signed-in administrator, right now, without waiting for a
    nudge to trigger. ?all=true sends one sample of every message that can go by email,
    using the live wording (including any admin customisation)."""
    from ..engagement import email as mailer
    from ..engagement.rules import SAMPLE_CONTEXT, render
    prefs = events.get_prefs(db, user.id)
    outgoing = []
    if all_messages:
        overrides = {t.rule: t for t in db.scalars(select(MessageTemplate))}
        for key, rule in RULES.items():
            if not rule.email or key not in SAMPLE_CONTEXT:
                continue
            ctx, link = SAMPLE_CONTEXT[key]
            t = overrides.get(key)
            body = render(t.body if t else rule.body, ctx)
            subject = render(t.email_subject if t and t.email_subject else rule.email_subject, ctx)
            outgoing.append((f"[Sample: {rule.category}] {subject}", body, link, rule.action))
    else:
        outgoing.append(("Test email from Minet Innovation Hub",
                         "This is a test of engagement email delivery. Reminders, milestones "
                         "and challenge updates will look like this.",
                         "/learn/my-learning", "Open My learning"))
    sent = []
    for subject, body, link, action in outgoing:
        mail = mailer.compose(to=user.email, name=user.name, subject=subject, body=body,
                              link=link, action=action, unsubscribe_token=prefs.unsubscribe_token)
        try:
            sent.append({"subject": subject, "message_id": mailer.send(mail)})
        except mailer.EmailError as exc:
            raise HTTPException(502, f"{subject}: {exc}")
    return {"provider": mailer.provider_name(), "to": mailer.redirect_address() or user.email,
            "count": len(sent), "sent": sent,
            "message_id": sent[0]["message_id"] if sent else None}


@router.get("/admin/deliveries")
def admin_deliveries(limit: int = Query(30, ge=1, le=200), db: Session = Depends(get_db),
                     _=Depends(require_permission("engagement:manage"))):
    rows = db.execute(select(EmailDelivery, Notification.rule).join(
        Notification, Notification.id == EmailDelivery.notification_id)
        .order_by(EmailDelivery.id.desc()).limit(limit)).all()
    # Operational view: rule, status and reason only. No recipients or message bodies.
    return {"items": [{"id": d.id, "rule": rule, "status": d.status, "reason": d.reason,
                       "scheduled_for": d.scheduled_for.isoformat(timespec="minutes"),
                       "sent_at": d.sent_at.isoformat(timespec="minutes") if d.sent_at else None,
                       "attempts": d.attempts, "provider": d.provider}
                      for d, rule in rows]}
