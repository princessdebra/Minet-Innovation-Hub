"""Engagement engine tests: streaks, time zones, recommendations, nudges, notifications,
email delivery, preferences, access control. Runs against the real database; everything
it creates (users, courses, events, notifications) is removed afterwards.
"""
from __future__ import annotations

import itertools
import uuid
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.engagement import clock, events, notifications, recommendations, streaks, tick
from app.engagement import settings as eng_settings
from app.engagement_models import (ActivityEvent, EmailDelivery, MessageTemplate, Notification,
                                   RecommendationEvent, UserPreferences)
from app.lms_models import Course, CourseModule, Enrollment, Lesson, LessonProgress
from app.main import app
from app.models import Challenge, Horizon, Idea, Stage, User

client = TestClient(app)
API = "/api/engagement"
_seq = itertools.count(1)


# ---------------------------------------------------------------------------
# A small, isolated world
# ---------------------------------------------------------------------------

class World:
    def __init__(self, db):
        self.db = db
        self.tag = uuid.uuid4().hex[:8]
        self.users: list[User] = []
        self.courses: list[Course] = []
        self.lessons: dict[int, list[Lesson]] = {}
        self.challenges: list[Challenge] = []

    def user(self, role="Employee", tz="Africa/Nairobi") -> User:
        n = next(_seq)
        u = User(name=f"Test Person {n}", initials="TP",
                 email=f"eng-{self.tag}-{n}@example.com", role=role)
        self.db.add(u)
        self.db.commit()
        prefs = events.get_prefs(self.db, u.id)
        prefs.timezone = tz
        self.db.commit()
        self.users.append(u)
        return u

    def course(self, title, category, tags=(), minutes=20, published_days_ago=60, lessons=2):
        c = Course(slug=f"eng-{self.tag}-{next(_seq)}", title=title, category=category,
                   tags=list(tags), estimated_minutes=minutes, owner_id=1, status="published",
                   published_at=datetime.now() - timedelta(days=published_days_ago))
        self.db.add(c)
        self.db.flush()
        m = CourseModule(course_id=c.id, title="Module", position=0)
        self.db.add(m)
        self.db.flush()
        self.lessons[c.id] = []
        for i in range(lessons):
            lesson = Lesson(module_id=m.id, title=f"{title} lesson {i + 1}", position=i,
                            estimated_minutes=10)
            self.db.add(lesson)
            self.lessons[c.id].append(lesson)
        self.db.commit()
        self.courses.append(c)
        return c

    def enrol(self, user, course, status="in_progress", when=None):
        when = when or datetime.now() - timedelta(days=10)
        e = Enrollment(user_id=user.id, course_id=course.id, status=status, enrolled_at=when,
                       started_at=when if status != "not_started" else None,
                       last_accessed_at=when,
                       completed_at=when if status == "completed" else None,
                       progress_percent=100 if status == "completed" else 0)
        self.db.add(e)
        self.db.commit()
        return e

    def complete_lesson(self, user, course, index, when):
        e = self.db.query(Enrollment).filter_by(user_id=user.id, course_id=course.id).first() \
            or self.enrol(user, course, when=when)
        lesson = self.lessons[course.id][index]
        self.db.add(LessonProgress(enrollment_id=e.id, lesson_id=lesson.id, status="completed",
                                   started_at=when, last_accessed_at=when, completed_at=when))
        self.db.commit()
        return lesson

    def challenge(self, closes_in_days=None, opens_days_ago=None):
        ch = Challenge(title=f"Test challenge {self.tag}-{next(_seq)}", how_might_we="HMW?",
                       source="Test", sponsor="Test", horizon_id=self.db.query(Horizon).first().id,
                       status="OPEN", is_illustrative=False,
                       closes_at=datetime.now() + timedelta(days=closes_in_days)
                       if closes_in_days is not None else None,
                       opens_at=datetime.now() - timedelta(days=opens_days_ago)
                       if opens_days_ago is not None else None)
        self.db.add(ch)
        self.db.commit()
        self.challenges.append(ch)
        return ch

    def cleanup(self):
        db = self.db
        db.rollback()
        uids = [u.id for u in self.users]
        cids = [c.id for c in self.courses]
        note_ids = [n.id for n in db.query(Notification).filter(Notification.user_id.in_(uids))]
        db.query(EmailDelivery).filter(EmailDelivery.notification_id.in_(note_ids or [-1])) \
            .delete(synchronize_session=False)
        for model in (Notification, RecommendationEvent, ActivityEvent, UserPreferences):
            db.query(model).filter(model.user_id.in_(uids or [-1])).delete(synchronize_session=False)
        db.query(Idea).filter(Idea.owner_id.in_(uids or [-1])).delete(synchronize_session=False)
        enrol_ids = [e.id for e in db.query(Enrollment).filter(Enrollment.course_id.in_(cids or [-1]))]
        db.query(LessonProgress).filter(LessonProgress.enrollment_id.in_(enrol_ids or [-1])) \
            .delete(synchronize_session=False)
        db.query(Enrollment).filter(Enrollment.id.in_(enrol_ids or [-1])).delete(synchronize_session=False)
        for c in cids:
            mids = [m.id for m in db.query(CourseModule).filter_by(course_id=c)]
            db.query(Lesson).filter(Lesson.module_id.in_(mids or [-1])).delete(synchronize_session=False)
            db.query(CourseModule).filter_by(course_id=c).delete(synchronize_session=False)
        db.query(Course).filter(Course.id.in_(cids or [-1])).delete(synchronize_session=False)
        db.query(Challenge).filter(Challenge.id.in_([c.id for c in self.challenges] or [-1])) \
            .delete(synchronize_session=False)
        # Signing in (as_user) leaves sessions and audit rows behind; they point at the users.
        from app.models import ActivityLog, AuthSession
        for model in (AuthSession, ActivityLog):
            db.query(model).filter(model.user_id.in_(uids or [-1])).delete(synchronize_session=False)
        db.query(User).filter(User.id.in_(uids or [-1])).delete(synchronize_session=False)
        db.commit()


@pytest.fixture
def world():
    with SessionLocal() as db:
        w = World(db)
        yield w
        w.cleanup()


@pytest.fixture
def cfg():
    with SessionLocal() as db:
        # Deterministic wording: never call a live AI provider from tests.
        return {**eng_settings.get_all(db), "ai": {"enabled": False}}


TEST_PASSWORD = "Engage-test-2026x"


def as_user(monkeypatch, user):
    """Sign the shared test client in as this user (the API now needs a real session)."""
    from app.security import hash_password
    with SessionLocal() as db:
        u = db.get(User, user.id)
        u.password_hash, u.must_change_password, u.is_active = hash_password(TEST_PASSWORD), False, True
        u.failed_attempts, u.locked_until = 0, None
        db.commit()
    client.cookies.clear()
    r = client.post("/api/auth/login", json={"email": user.email, "password": TEST_PASSWORD})
    assert r.status_code == 200, r.text


def at(day_offset: int, hour: int = 12) -> datetime:
    base = datetime.now().replace(hour=hour, minute=0, second=0, microsecond=0)
    return base + timedelta(days=day_offset)


# ---------------------------------------------------------------------------
# Streaks and goals
# ---------------------------------------------------------------------------

def test_streak_counts_consecutive_learning_days_not_app_opens(world, cfg):
    u = world.user()
    c = world.course("Design Thinking", "Innovation", lessons=4)
    for i, d in enumerate((-2, -1, 0)):
        world.complete_lesson(u, c, i, at(d))
    events.record(world.db, u.id, "challenge_viewed", "challenge", 999999, at(-5))  # not learning
    events.sync_user(world.db, u.id)
    s = streaks.summary(world.db, u.id, events.get_prefs(world.db, u.id), cfg, at(0, 18))
    assert (s["current"], s["state"], s["total_learning_days"]) == (3, "active_today", 3)
    assert s["headline"] == "You're on a 3-day learning streak!"
    assert s["goal"]["type"] == "days" and s["goal"]["progress"] >= 1


def test_streak_is_at_risk_not_broken_until_the_day_ends(world, cfg):
    u = world.user()
    c = world.course("DT", "Innovation", lessons=3)
    world.complete_lesson(u, c, 0, at(-2))
    world.complete_lesson(u, c, 1, at(-1))
    events.sync_user(world.db, u.id)
    s = streaks.summary(world.db, u.id, events.get_prefs(world.db, u.id), cfg, at(0, 9))
    assert (s["current"], s["state"]) == (2, "at_risk")
    assert "keep it going" in s["prompt"]


def test_learning_days_are_counted_in_the_employees_own_time_zone(world, cfg):
    nairobi, new_york = world.user(tz="Africa/Nairobi"), world.user(tz="America/New_York")
    c = world.course("TZ", "Innovation", lessons=2)
    late = at(-1, 23).replace(minute=30)          # 23:30 and 00:30 server (Nairobi) time
    for u in (nairobi, new_york):
        world.complete_lesson(u, c, 0, late)
        world.complete_lesson(u, c, 1, late + timedelta(hours=1))
        events.sync_user(world.db, u.id)
    now = at(0, 12)
    s_nbo = streaks.summary(world.db, nairobi.id, events.get_prefs(world.db, nairobi.id), cfg, now)
    s_ny = streaks.summary(world.db, new_york.id, events.get_prefs(world.db, new_york.id), cfg, now)
    assert s_nbo["total_learning_days"] == 2      # two local days in Nairobi
    assert s_ny["total_learning_days"] == 1       # same afternoon in New York


def test_streak_protection_is_transparent_and_optional(world, cfg):
    u = world.user()
    c = world.course("P", "Innovation", lessons=3)
    today = at(0, 12)
    # Keep the gap inside one calendar week so the weekly allowance applies.
    if today.weekday() < 3:
        today += timedelta(days=3 - today.weekday())
    for i, d in enumerate((-3, -1, 0)):
        world.complete_lesson(u, c, i, today + timedelta(days=d))
    events.sync_user(world.db, u.id)
    prefs = events.get_prefs(world.db, u.id)
    off = streaks.summary(world.db, u.id, prefs, cfg, today)
    on_cfg = {**cfg, "streaks": {**cfg["streaks"], "protection_days_per_week": 1}}
    on = streaks.summary(world.db, u.id, prefs, on_cfg, today)
    assert off["current"] == 2 and off["protected_days"] == []
    assert on["current"] == 3 and len(on["protected_days"]) == 1
    assert on["total_learning_days"] == 3         # protection never inflates activity


# ---------------------------------------------------------------------------
# Clock: reminder hour and quiet hours
# ---------------------------------------------------------------------------

def test_reminders_wait_for_the_preferred_hour_and_never_go_at_night():
    seven_am = datetime.now().replace(hour=7, minute=0, second=0, microsecond=0)
    when = clock.next_send_time(seven_am, tz_name="Africa/Nairobi", reminder_hour=9,
                                quiet_start=20, quiet_end=7, at_reminder_hour=True)
    assert when == seven_am.replace(hour=9)
    late = seven_am.replace(hour=22)
    when = clock.next_send_time(late, tz_name="Africa/Nairobi", reminder_hour=9,
                                quiet_start=20, quiet_end=7, at_reminder_hour=False)
    assert when == (late + timedelta(days=1)).replace(hour=7)      # end of quiet hours
    when = clock.next_send_time(seven_am, tz_name="Africa/Nairobi", reminder_hour=23,
                                quiet_start=20, quiet_end=7, at_reminder_hour=True)
    assert when.hour == 7                                           # 23:00 is quiet -> 07:00
    assert clock.in_quiet_hours(23, 20, 7) and not clock.in_quiet_hours(12, 20, 7)


# ---------------------------------------------------------------------------
# Nudges, dedupe, caps, relevance and email delivery
# ---------------------------------------------------------------------------

def test_missed_day_reminder_fires_once_at_the_reminder_hour(world, cfg):
    u = world.user()
    c = world.course("M", "Innovation", lessons=6)   # long course: no "almost done" nudge
    world.complete_lesson(u, c, 0, at(-2))
    now = at(0, 6)
    first = tick.evaluate_user(world.db, u, cfg, now)
    second = tick.evaluate_user(world.db, u, cfg, now)
    rules = [n.rule for n in first]
    assert "learning.missed_day" in rules and second == []
    note = next(n for n in first if n.rule == "learning.missed_day")
    delivery = world.db.query(EmailDelivery).filter_by(notification_id=note.id).one()
    assert delivery.status == "scheduled" and delivery.scheduled_for.hour == 9


def test_email_is_sent_once_and_suppressed_if_the_employee_already_learned(world, cfg, monkeypatch):
    monkeypatch.setenv("EMAIL_PROVIDER", "log")
    a, b = world.user(), world.user()
    c = world.course("E", "Innovation", lessons=6)
    for u in (a, b):
        world.complete_lesson(u, c, 0, at(-2))
        tick.evaluate_user(world.db, u, cfg, at(0, 6))
    world.complete_lesson(b, c, 1, at(0, 8))       # b learned before the 09:00 email
    events.sync_user(world.db, b.id)
    send_at = at(0, 9).replace(minute=1)
    first = notifications.send_due(world.db, cfg, tick.still_relevant, send_at,
                                   only_user_ids=[a.id, b.id])
    again = notifications.send_due(world.db, cfg, tick.still_relevant, send_at,
                                   only_user_ids=[a.id, b.id])
    assert first == {"sent": 1, "failed": 0, "suppressed": 1}
    assert again == {"sent": 0, "failed": 0, "suppressed": 0}
    statuses = {d.user_id: (d.status, d.provider) for d in
                world.db.query(EmailDelivery).filter(EmailDelivery.user_id.in_([a.id, b.id]))}
    assert statuses[a.id] == ("sent", "log") and statuses[b.id][0] == "suppressed"


def test_daily_learning_email_cap_and_opt_out(world, cfg):
    u = world.user()
    c1, c2 = world.course("A", "Innovation", lessons=3), world.course("B", "Innovation", lessons=3)
    prefs = events.get_prefs(world.db, u.id)
    make = lambda key, course: notifications.create(
        world.db, user=u, prefs=prefs, cfg=cfg, rule_key="learning.almost_done",
        dedupe_key=key, context={"course": course.title, "remaining": 1, "plural": ""},
        link="/x", now=at(0, 10))
    n1 = make("almost:a", c1)
    cfg_nocool = {**cfg, "rules": {"learning.almost_done": {"cooldown_hours": 0}}}
    n2 = notifications.create(world.db, user=u, prefs=prefs, cfg=cfg_nocool,
                              rule_key="learning.almost_done", dedupe_key="almost:b",
                              context={"course": c2.title}, link="/x", now=at(0, 10))
    d = {x.notification_id: x for x in world.db.query(EmailDelivery).filter_by(user_id=u.id)}
    assert d[n1.id].status == "scheduled"
    assert d[n2.id].status == "suppressed" and "Daily" in d[n2.id].reason
    prefs.email_enabled = False
    world.db.commit()
    n3 = notifications.create(world.db, user=u, prefs=prefs, cfg=cfg_nocool,
                              rule_key="milestone.course_completed", dedupe_key="done:a",
                              context={"course": c1.title, "next_hint": ""}, link="/x",
                              now=at(0, 11))
    d3 = world.db.query(EmailDelivery).filter_by(notification_id=n3.id).one()
    assert d3.status == "suppressed" and "turned off" in d3.reason
    assert n3.in_app is True                       # opting out of email keeps in-app


def test_switched_off_category_and_disabled_template_create_nothing(world, cfg):
    u = world.user()
    world.challenge()
    prefs = events.get_prefs(world.db, u.id)
    prefs.categories = {"innovation": False}
    world.db.commit()
    assert all(n.category != "innovation" for n in tick.evaluate_user(world.db, u, cfg, at(0)))
    prefs.categories = {}
    world.db.add(MessageTemplate(rule="innovation.idea_quiet", enabled=False, title="t", body="b"))
    world.db.commit()
    try:
        assert all(n.rule != "innovation.idea_quiet"
                   for n in tick.evaluate_user(world.db, u, cfg, at(0)))
    finally:
        world.db.query(MessageTemplate).filter_by(rule="innovation.idea_quiet").delete()
        world.db.commit()


def test_challenge_deadline_nudge_and_relevance_after_an_idea(world, cfg):
    u = world.user()
    ch = world.challenge(closes_in_days=2)
    created = tick.evaluate_user(world.db, u, cfg, datetime.now())
    note = next(n for n in created if n.rule == "innovation.deadline")
    assert ch.title in note.title and tick.still_relevant(world.db, note)
    world.db.add(Idea(title="My idea", owner_id=u.id, stage_id=world.db.query(Stage).first().id,
                      challenge_id=ch.id, status="Submitted", submitted_at=datetime.now()))
    world.db.commit()
    assert not tick.still_relevant(world.db, note)


def test_almost_done_and_course_completed_nudges(world, cfg):
    u = world.user()
    c = world.course("Almost", "Innovation", lessons=3)
    world.complete_lesson(u, c, 0, at(-1))
    world.complete_lesson(u, c, 1, at(0, 8))
    rules = {n.rule for n in tick.evaluate_user(world.db, u, cfg, at(0, 10))}
    assert "learning.almost_done" in rules
    e = world.db.query(Enrollment).filter_by(user_id=u.id, course_id=c.id).one()
    e.status, e.completed_at = "completed", at(0, 11)
    world.db.commit()
    later = tick.evaluate_user(world.db, u, cfg, at(0, 12))
    done = next(n for n in later if n.rule == "milestone.course_completed")
    assert c.title in done.title


# ---------------------------------------------------------------------------
# Recommendations
# ---------------------------------------------------------------------------

def _collab_world(world, co_learners: int):
    me = world.user()
    a = world.course("Design Thinking Fundamentals", "Design", ["design thinking"])
    b = world.course("Creative Problem Solving", "Creativity", ["creativity"])
    world.enrol(me, a, status="completed")
    for _ in range(co_learners):
        other = world.user()
        world.enrol(other, a, status="completed")
        world.enrol(other, b, status="in_progress")
    return me, a, b


def test_people_also_learned_needs_enough_real_co_learners(world, cfg):
    me, a, b = _collab_world(world, co_learners=3)
    data = recommendations.build(world.db, me.id, events.get_prefs(world.db, me.id), cfg)
    section = next(s for s in data["sections"] if s["key"] == "people_also_learned")
    item = next(i for i in section["items"] if i["id"] == b.id)
    assert item["reason"] == f"3 colleagues who learned {a.title} also learned this."


def test_below_the_threshold_no_social_proof_is_claimed(world, cfg):
    me, a, b = _collab_world(world, co_learners=2)
    data = recommendations.build(world.db, me.id, events.get_prefs(world.db, me.id), cfg)
    items = [i for s in data["sections"] for i in s["items"]]
    assert all("colleagues" not in i["reason"] for i in items)
    assert all(s["key"] != "people_also_learned" for s in data["sections"])


def test_recommendations_explain_themselves_and_exclude_completed_and_dismissed(world, cfg):
    me = world.user()
    done = world.course("Innovation Management", "Innovation", ["innovation"])
    related = world.course("Advanced Innovation", "Innovation", ["innovation"])
    other = world.course("Spreadsheets", "Finance", ["excel"])
    world.enrol(me, done, status="completed")
    prefs = events.get_prefs(world.db, me.id)
    data = recommendations.build(world.db, me.id, prefs, cfg)
    ids = [i["id"] for s in data["sections"] for i in s["items"]]
    assert done.id not in ids and related.id in ids
    picked = next(i for s in data["sections"] for i in s["items"] if i["id"] == related.id)
    assert picked["reason"].startswith("Related to Innovation")
    world.db.add(RecommendationEvent(user_id=me.id, item_id=related.id, section="picked_for_you",
                                     event="dismiss"))
    world.db.commit()
    ids = [i["id"] for s in recommendations.build(world.db, me.id, prefs, cfg)["sections"]
           for i in s["items"]]
    assert related.id not in ids
    assert other.id in ids                          # explore something new


def test_continue_learning_and_next_step(world, cfg):
    me = world.user()
    c = world.course("Ongoing", "Innovation", lessons=3)
    world.complete_lesson(me, c, 0, at(-1))
    data = recommendations.build(world.db, me.id, events.get_prefs(world.db, me.id), cfg)
    assert data["sections"][0]["key"] == "continue"
    assert data["next_step"]["lesson_id"] == world.lessons[c.id][1].id


# ---------------------------------------------------------------------------
# API: ownership, preferences, events, unsubscribe, admin access
# ---------------------------------------------------------------------------

def test_notifications_are_private_to_their_owner(world, cfg, monkeypatch):
    a, b = world.user(), world.user()
    prefs = events.get_prefs(world.db, b.id)
    note = notifications.create(world.db, user=b, prefs=prefs, cfg=cfg,
                                rule_key="innovation.idea_quiet", dedupe_key="x",
                                context={}, link="/ideas/new")
    as_user(monkeypatch, a)
    assert client.post(f"{API}/me/notifications/{note.id}/read").status_code == 404
    assert note.id not in [n["id"] for n in client.get(f"{API}/me/notifications").json()["items"]]
    as_user(monkeypatch, b)
    listing = client.get(f"{API}/me/notifications").json()
    assert listing["unread"] == 1 and listing["items"][0]["id"] == note.id
    assert client.post(f"{API}/me/notifications/read-all").json()["marked"] == 1
    assert client.get(f"{API}/me/notifications").json()["unread"] == 0


def test_preferences_validate_and_persist(world, monkeypatch):
    u = world.user()
    as_user(monkeypatch, u)
    bad = client.put(f"{API}/me/preferences", json={"timezone": "Mars/Base", "goal_type": "days",
                                                    "goal_target": 9})
    assert bad.status_code == 422
    assert set(bad.json()["detail"]["errors"]) == {"timezone", "goal_target"}
    ok = client.put(f"{API}/me/preferences", json={
        "timezone": "Europe/London", "reminder_hour": 18, "goal_type": "lessons",
        "goal_target": 4, "categories": {"innovation": False}, "interests": ["Design", " "]})
    assert ok.status_code == 200
    body = ok.json()
    assert body["timezone"] == "Europe/London" and body["categories"]["innovation"] is False
    assert body["interests"] == ["Design"] and body["goal_target"] == 4
    summary = client.get(f"{API}/me").json()
    assert summary["streak"]["goal"]["type"] == "lessons"


def test_recommendation_impressions_are_not_double_counted(world, monkeypatch):
    u = world.user()
    c = world.course("Imp", "Innovation")
    as_user(monkeypatch, u)
    payload = {"events": [{"item_id": c.id, "section": "picked_for_you", "event": "impression"}]}
    for _ in range(3):
        assert client.post(f"{API}/me/recommendations/events", json=payload).status_code == 204
    click = {"events": [{"item_id": c.id, "section": "picked_for_you", "event": "click"}]}
    client.post(f"{API}/me/recommendations/events", json=click)
    kinds = [e.event for e in world.db.query(RecommendationEvent).filter_by(user_id=u.id)]
    assert sorted(kinds) == ["click", "impression"]


def test_unsubscribe_link_turns_off_optional_email(world):
    u = world.user()
    token = events.get_prefs(world.db, u.id).unsubscribe_token
    assert client.get(f"{API}/unsubscribe/{token}").status_code == 200
    world.db.rollback()   # end the snapshot (MariaDB REPEATABLE READ) before re-reading
    assert events.get_prefs(world.db, u.id).email_enabled is False
    assert client.get(f"{API}/unsubscribe/not-a-token").status_code == 404


def test_admin_endpoints_enforce_roles_when_rbac_is_on(world, monkeypatch):
    employee, admin = world.user(role="Employee"), world.user(role="InnovationAdmin")
    monkeypatch.setenv("LMS_ENFORCE_ROLES", "true")
    as_user(monkeypatch, employee)
    for path in ("/admin/settings", "/admin/analytics", "/admin/templates"):
        assert client.get(f"{API}{path}").status_code == 403
    assert client.get(f"{API}/me").status_code == 200      # own data still available
    as_user(monkeypatch, admin)
    assert client.get(f"{API}/admin/settings").status_code == 200
    analytics = client.get(f"{API}/admin/analytics").json()
    assert analytics["notifications"]["opens_tracked"] is False


def test_settings_reject_unsafe_values(world, monkeypatch):
    as_user(monkeypatch, world.user(role="InnovationAdmin"))
    r = client.put(f"{API}/admin/settings/recommendations", json={"min_co_learners": 1})
    assert r.status_code == 422 and "privacy" in str(r.json())
    assert client.put(f"{API}/admin/settings/bogus", json={}).status_code == 422
    r = client.put(f"{API}/admin/settings/streaks", json={"qualifying": ["opened_app"]})
    assert r.status_code == 422


def test_template_override_changes_wording_and_reset_restores_it(world, cfg, monkeypatch):
    u = world.user(role="InnovationAdmin")
    as_user(monkeypatch, u)
    r = client.put(f"{API}/admin/templates/innovation.idea_quiet", json={
        "enabled": True, "title": "Got an idea?", "body": "Tell us what could be better."})
    try:
        assert r.status_code == 200
        note = notifications.create(world.db, user=u, prefs=events.get_prefs(world.db, u.id),
                                    cfg=cfg, rule_key="innovation.idea_quiet", dedupe_key="t1",
                                    context={}, link=None)
        assert note.title == "Got an idea?"
    finally:
        client.delete(f"{API}/admin/templates/innovation.idea_quiet")
    world.db.rollback()   # end the snapshot (MariaDB REPEATABLE READ) before re-reading
    assert world.db.get(MessageTemplate, "innovation.idea_quiet") is None


def test_admin_test_email_sends_immediately_and_requires_permission(world, monkeypatch):
    admin, employee = world.user(role="InnovationAdmin"), world.user(role="Employee")
    monkeypatch.setenv("LMS_ENFORCE_ROLES", "true")
    as_user(monkeypatch, employee)
    assert client.post(f"{API}/admin/test-email").status_code == 403
    as_user(monkeypatch, admin)
    r = client.post(f"{API}/admin/test-email")
    assert r.status_code == 200 and r.json()["provider"] == "log"     # tests never send real mail
    assert r.json()["to"] == admin.email


def test_admin_can_send_a_sample_of_every_email_type(world, monkeypatch):
    from app.engagement.rules import RULES, SAMPLE_CONTEXT
    as_user(monkeypatch, world.user(role="InnovationAdmin"))
    r = client.post(f"{API}/admin/test-email?all=true").json()
    emailable = [k for k, rule in RULES.items() if rule.email]
    assert set(emailable) <= set(SAMPLE_CONTEXT)          # every email type has a sample
    assert r["count"] == len(emailable) and r["provider"] == "log"
    assert all("{" not in s["subject"] for s in r["sent"])   # placeholders all filled
