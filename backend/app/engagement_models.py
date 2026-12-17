"""Engagement engine tables: activity events, preferences, recommendations feedback,
notifications, email deliveries, templates and admin settings.

Design rules:
  * Nothing here duplicates LMS facts. Lesson completion, enrolment, attempts and
    certificates stay in the lms_* tables; `eng_activity_events` is a derived,
    idempotent log (unique per source row) used for streaks and analytics.
  * Every notification carries a per-user `dedupe_key` with a unique constraint, so a
    trigger can be evaluated any number of times and still notify at most once.
  * Every email has exactly one delivery row per notification (unique), so a retry or a
    second worker can never send it twice.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import (JSON, Boolean, DateTime, ForeignKey, Index, Integer, String, Text,
                        UniqueConstraint, func)
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base

ACTIVITY_KINDS = ("lesson_completed", "lesson_started", "assessment_submitted",
                  "assessment_passed", "course_completed", "idea_submitted",
                  "challenge_viewed")
REC_EVENTS = ("impression", "click", "enrol", "start", "complete", "dismiss")
NOTIFICATION_CATEGORIES = ("learning", "milestones", "recommendations", "innovation", "idea_review")
DELIVERY_STATUSES = ("scheduled", "sent", "failed", "suppressed")


class ActivityEvent(Base):
    """One meaningful thing a user did. Opening the app is never an event."""
    __tablename__ = "eng_activity_events"
    __table_args__ = (
        UniqueConstraint("user_id", "kind", "ref_type", "ref_id", name="uq_eng_activity_source"),
        Index("ix_eng_activity_user_time", "user_id", "occurred_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(30))
    ref_type: Mapped[str] = mapped_column(String(30))
    ref_id: Mapped[int] = mapped_column(Integer)
    minutes: Mapped[int] = mapped_column(Integer, default=0)
    meta: Mapped[Optional[dict]] = mapped_column(JSON)
    occurred_at: Mapped[datetime] = mapped_column(DateTime)  # server-local naive, like lms_*


class UserPreferences(Base):
    """A user's own learning goal and notification choices. Created on first read."""
    __tablename__ = "eng_user_preferences"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"),
                                         primary_key=True)
    timezone: Mapped[str] = mapped_column(String(64), default="Africa/Nairobi")
    reminder_hour: Mapped[int] = mapped_column(Integer, default=9)
    quiet_start_hour: Mapped[int] = mapped_column(Integer, default=20)
    quiet_end_hour: Mapped[int] = mapped_column(Integer, default=7)
    email_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    in_app_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    categories: Mapped[Optional[dict]] = mapped_column(JSON)   # category -> bool (optional ones)
    goal_type: Mapped[str] = mapped_column(String(16), default="days")  # days | minutes | lessons
    goal_target: Mapped[int] = mapped_column(Integer, default=3)
    interests: Mapped[Optional[list]] = mapped_column(JSON)
    unsubscribe_token: Mapped[str] = mapped_column(String(48), unique=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(),
                                                 onupdate=func.now())


class RecommendationEvent(Base):
    """Feedback on a recommendation: shown, clicked, enrolled, started, completed, dismissed."""
    __tablename__ = "eng_recommendation_events"
    __table_args__ = (Index("ix_eng_rec_user_item", "user_id", "item_type", "item_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    item_type: Mapped[str] = mapped_column(String(20), default="course")
    item_id: Mapped[int] = mapped_column(Integer)
    section: Mapped[str] = mapped_column(String(30))
    event: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Notification(Base):
    __tablename__ = "eng_notifications"
    __table_args__ = (
        UniqueConstraint("user_id", "dedupe_key", name="uq_eng_notification_dedupe"),
        Index("ix_eng_notification_user_created", "user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    rule: Mapped[str] = mapped_column(String(48))
    category: Mapped[str] = mapped_column(String(20))
    dedupe_key: Mapped[str] = mapped_column(String(190))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    link: Mapped[Optional[str]] = mapped_column(String(300))
    action_label: Mapped[Optional[str]] = mapped_column(String(60))
    priority: Mapped[int] = mapped_column(Integer, default=50)
    variant: Mapped[str] = mapped_column(String(2), default="A")
    context: Mapped[Optional[dict]] = mapped_column(JSON)
    in_app: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    read_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    clicked_at: Mapped[Optional[datetime]] = mapped_column(DateTime)


class EmailDelivery(Base):
    __tablename__ = "eng_email_deliveries"

    id: Mapped[int] = mapped_column(primary_key=True)
    notification_id: Mapped[int] = mapped_column(
        ForeignKey("eng_notifications.id", ondelete="CASCADE"), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    to_address: Mapped[str] = mapped_column(String(160))
    subject: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(16), default="scheduled", index=True)
    reason: Mapped[Optional[str]] = mapped_column(String(200))
    scheduled_for: Mapped[datetime] = mapped_column(DateTime, index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[Optional[str]] = mapped_column(Text)
    provider: Mapped[Optional[str]] = mapped_column(String(20))
    provider_message_id: Mapped[Optional[str]] = mapped_column(String(190))
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class MessageTemplate(Base):
    """Admin overrides of the built-in wording for one nudge rule. Absent = built-in."""
    __tablename__ = "eng_message_templates"

    rule: Mapped[str] = mapped_column(String(48), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    body_b: Mapped[Optional[str]] = mapped_column(Text)  # optional A/B variant
    email_subject: Mapped[Optional[str]] = mapped_column(String(200))
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(),
                                                 onupdate=func.now())


class EngagementSetting(Base):
    """System-wide engagement configuration. Keys absent here use the coded defaults."""
    __tablename__ = "eng_settings"

    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[Optional[dict]] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(),
                                                 onupdate=func.now())
    updated_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))


class MessageCache(Base):
    """Cached AI phrasing, keyed by a hash of the (non-personal) prompt facts."""
    __tablename__ = "eng_message_cache"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
