"""Creating notifications and delivering their emails, safely.

Guarantees:
  * At most one notification per (user, dedupe_key) -- a unique constraint, so concurrent
    evaluations cannot duplicate it.
  * A rule does not fire again for the same user inside its cooldown.
  * Optional categories respect the employee's switches; admins can disable rules,
    categories and channels system-wide.
  * In-app notifications are capped per local day (thanks and milestones excepted).
  * Emails: one delivery row per notification (unique). Sent only if the employee allows
    email, at their reminder hour or outside quiet hours, within the daily learning cap
    and the weekly engagement cap (deadline-type rules bypass the weekly cap only).
  * Right before sending, the trigger is re-checked; if the employee already did the thing
    (finished the lesson, learned today, submitted the idea) the email is suppressed.
  * Claiming a delivery is an atomic UPDATE ... WHERE status='scheduled', so two workers
    can never send the same email.
"""
from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timedelta
from typing import Callable, Optional

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..engagement_models import (EmailDelivery, MessageTemplate, Notification,
                                 UserPreferences)
from ..models import User
from . import clock, email as mailer
from .rules import RULES, render

log = logging.getLogger("minet.engagement.notifications")

# Messages about the employee's own idea are part of the process, not nudges: always shown,
# and not switched off by the optional-category settings.
IDEA_REVIEW_RULES = {"innovation.idea_returned", "innovation.idea_advanced", "innovation.idea_archived"}
ALWAYS_SHOWN = {"innovation.idea_thanks", "milestone.course_completed", "milestone.streak"} | IDEA_REVIEW_RULES


def rule_config(cfg: dict, key: str) -> dict:
    return (cfg.get("rules") or {}).get(key) or {}


def category_allowed(prefs: UserPreferences, cfg: dict, category: str) -> bool:
    if not cfg["categories"].get(category, True):
        return False
    return (prefs.categories or {}).get(category, True)


def _variant(user_id: int, rule: str, template: Optional[MessageTemplate], cfg: dict) -> str:
    if not (cfg["experiments"].get("enabled") and template and template.body_b):
        return "A"
    digest = hashlib.sha256(f"{user_id}:{rule}".encode()).digest()
    return "B" if digest[0] % 2 else "A"


def _local_day_bounds(now: datetime, tz: str) -> datetime:
    local = clock.to_local(now, tz).replace(hour=0, minute=0, second=0, microsecond=0)
    return clock.to_server_naive(local)


def create(db: Session, *, user: User, prefs: UserPreferences, cfg: dict, rule_key: str,
           dedupe_key: str, context: dict, link: str | None, now: datetime | None = None
           ) -> Optional[Notification]:
    """Create one notification if every guard passes. Returns None when suppressed."""
    now = now or datetime.now()
    rule = RULES[rule_key]
    override = rule_config(cfg, rule_key)
    if override.get("enabled") is False:
        return None
    if rule_key not in IDEA_REVIEW_RULES and not category_allowed(prefs, cfg, rule.category):
        return None
    template = db.get(MessageTemplate, rule_key)
    if template and not template.enabled:
        return None
    if not (cfg["channels"]["in_app"] and prefs.in_app_enabled) and not rule.email:
        return None

    if db.scalar(select(Notification.id).where(Notification.user_id == user.id,
                                               Notification.dedupe_key == dedupe_key)):
        return None
    cooldown = int(override.get("cooldown_hours", rule.cooldown_hours))
    if cooldown and db.scalar(select(Notification.id).where(
            Notification.user_id == user.id, Notification.rule == rule_key,
            Notification.created_at >= now - timedelta(hours=cooldown))):
        return None
    if rule_key not in ALWAYS_SHOWN:
        today_start = _local_day_bounds(now, prefs.timezone)
        shown_today = db.scalar(select(func.count(Notification.id)).where(
            Notification.user_id == user.id, Notification.created_at >= today_start,
            Notification.rule.not_in(list(ALWAYS_SHOWN)))) or 0
        if shown_today >= cfg["limits"]["max_in_app_per_day"]:
            return None

    variant = _variant(user.id, rule_key, template, cfg)
    title = render(template.title if template else rule.title, context)
    body_text = (template.body_b if variant == "B" else template.body) if template else rule.body
    body = render(body_text, context)
    subject = render((template.email_subject if template and template.email_subject
                      else rule.email_subject), context)

    note = Notification(
        user_id=user.id, rule=rule_key, category=rule.category, dedupe_key=dedupe_key,
        title=title[:200], body=body, link=link, action_label=rule.action,
        priority=rule.priority, variant=variant, context=context, created_at=now,
        in_app=bool(cfg["channels"]["in_app"] and prefs.in_app_enabled))
    try:
        with db.begin_nested():
            db.add(note)
            db.flush()
    except IntegrityError:
        return None   # created concurrently: the unique constraint did its job

    if rule.email:
        _schedule_email(db, note, rule, user, prefs, cfg, subject, now)
    db.commit()
    return note


def _schedule_email(db: Session, note: Notification, rule, user: User,
                    prefs: UserPreferences, cfg: dict, subject: str, now: datetime) -> None:
    reason = None
    if not cfg["channels"]["email"]:
        reason = "Email channel disabled by an administrator."
    elif not prefs.email_enabled:
        reason = "Employee turned off optional emails."
    elif not user.email:
        reason = "No email address."
    elif mailer.provider_name() == "disabled":
        reason = "EMAIL_PROVIDER=disabled."
    when = clock.next_send_time(now, tz_name=prefs.timezone, reminder_hour=prefs.reminder_hour,
                                quiet_start=prefs.quiet_start_hour,
                                quiet_end=prefs.quiet_end_hour,
                                at_reminder_hour=rule.at_reminder_hour)
    if reason is None:
        reason = _cap_reason(db, user.id, prefs, cfg, rule, when)
    db.add(EmailDelivery(
        notification_id=note.id, user_id=user.id, to_address=user.email or "",
        subject=subject[:200], status="suppressed" if reason else "scheduled", reason=reason,
        scheduled_for=when))


def _cap_reason(db: Session, user_id: int, prefs: UserPreferences, cfg: dict, rule,
                when: datetime) -> Optional[str]:
    limits = cfg["limits"]
    live = ("scheduled", "sent")
    day_start = _local_day_bounds(when, prefs.timezone)
    q = (select(func.count(EmailDelivery.id))
         .join(Notification, Notification.id == EmailDelivery.notification_id)
         .where(EmailDelivery.user_id == user_id, EmailDelivery.status.in_(live)))
    if rule.category == "learning":
        same_day = db.scalar(q.where(Notification.category == "learning",
                                     EmailDelivery.scheduled_for >= day_start,
                                     EmailDelivery.scheduled_for < day_start + timedelta(days=1))) or 0
        if same_day >= limits["max_learning_emails_per_day"]:
            return "Daily learning-reminder email limit reached."
    if not rule.essential:
        week = db.scalar(q.where(Notification.category != "milestones",
                                 EmailDelivery.scheduled_for >= when - timedelta(days=7))) or 0
        if week >= limits["max_engagement_emails_per_week"]:
            return "Weekly engagement email limit reached."
    return None


def send_due(db: Session, cfg: dict, still_relevant: Callable[[Session, Notification], bool],
             now: datetime | None = None, batch: int = 50,
             only_user_ids: list[int] | None = None) -> dict:
    """Send scheduled emails whose time has come. Returns counts."""
    now = now or datetime.now()
    counts = {"sent": 0, "failed": 0, "suppressed": 0}
    q = select(EmailDelivery).where(EmailDelivery.status == "scheduled",
                                    EmailDelivery.scheduled_for <= now)
    if only_user_ids is not None:
        q = q.where(EmailDelivery.user_id.in_(only_user_ids or [-1]))
    due = list(db.scalars(q.order_by(EmailDelivery.scheduled_for).limit(batch)))
    for delivery in due:
        claimed = db.execute(update(EmailDelivery).where(
            EmailDelivery.id == delivery.id, EmailDelivery.status == "scheduled")
            .values(status="sending", attempts=EmailDelivery.attempts + 1))
        db.commit()
        if claimed.rowcount != 1:
            continue
        db.refresh(delivery)
        note = db.get(Notification, delivery.notification_id)
        user = db.get(User, delivery.user_id)
        prefs = db.get(UserPreferences, delivery.user_id)
        reason = None
        if not note or not user or not prefs:
            reason = "Recipient no longer exists."
        elif not prefs.email_enabled or not cfg["channels"]["email"]:
            reason = "Email turned off before sending."
        elif not still_relevant(db, note):
            reason = "No longer relevant: the employee already acted."
        if reason:
            delivery.status, delivery.reason = "suppressed", reason
            counts["suppressed"] += 1
            db.commit()
            continue
        try:
            mail = mailer.compose(to=delivery.to_address, name=user.name,
                                  subject=delivery.subject, body=note.body, link=note.link,
                                  action=note.action_label,
                                  unsubscribe_token=prefs.unsubscribe_token)
            delivery.provider_message_id = mailer.send(mail)
            delivery.provider = mailer.provider_name()
            delivery.status, delivery.sent_at = "sent", datetime.now()
            counts["sent"] += 1
        except Exception as exc:
            delivery.last_error = str(exc)[:1000]
            if delivery.attempts >= 3:
                delivery.status = "failed"
                counts["failed"] += 1
            else:   # retry later with backoff
                delivery.status = "scheduled"
                delivery.scheduled_for = now + timedelta(minutes=15 * delivery.attempts)
        db.commit()
    return counts
