"""Role matrix, route protection, levels, challenge approval and the IT admin boundary.

Four roles: Employee, InnovationAdmin, ITAdmin, SuperAdmin.
"""
import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.db import SessionLocal
from app.main import app
from app.models import ActivityLog, Challenge, LevelChange, User
from helpers import ALEX, AMINA, IT, PETER, admin_client, login, user_id
from test_lms import _add_lesson, _delete_course, _publish

LMS_ADMIN = "/api/lms/admin"

# The only routes that may be called without signing in.
PUBLIC = {
    ("GET", "/api/health"),
    ("POST", "/api/auth/login"),
    ("GET", "/api/lms/certificates/verify/{code}"),
    ("GET", "/api/engagement/unsubscribe/{token}"),   # the opt-out link in emails; guarded by a secret token
}

NEW_CHALLENGE = {
    "title": "Role test challenge", "how_might_we": "How might we test the approval flow end to end?",
    "source": "Employee ideas", "horizon": "Core", "sponsor": "Test sponsor (role)",
}


def _cleanup_challenge(cid: int) -> None:
    with SessionLocal() as db:
        db.execute(delete(ActivityLog).where(ActivityLog.entity_type == "challenge", ActivityLog.entity_id == cid))
        c = db.get(Challenge, cid)
        if c:
            db.delete(c)
        db.commit()


# ------------------------------------------------------------------ route protection
def test_every_route_requires_sign_in_except_the_public_ones():
    anonymous = TestClient(app)
    leaks = []
    for path, methods in app.openapi()["paths"].items():
        for method in methods:
            if (method.upper(), path) in PUBLIC:
                continue
            url = re.sub(r"\{[^}]+\}", "1", path)
            r = anonymous.request(method.upper(), url, json={})
            if r.status_code != 401:
                leaks.append((method.upper(), path, r.status_code))
    assert not leaks, f"These routes answered a signed-out request: {leaks}"


def test_certificate_verification_is_public():
    r = TestClient(app).get("/api/lms/certificates/verify/NOSUCHCODE")
    assert r.status_code == 200 and r.json()["valid"] is False


def test_the_four_roles_exist_and_old_ones_are_gone():
    from app.security import ROLES
    assert set(ROLES) == {"Employee", "InnovationAdmin", "ITAdmin", "SuperAdmin"}


# ------------------------------------------------------------------ Employee
def test_employee_has_no_admin_or_authoring_access():
    c = login(*ALEX)
    for url in ("/api/admin/overview", "/api/admin/users", "/api/admin/activity", "/api/admin/ideas",
                "/api/admin/security/overview", "/api/admin/security/accounts", "/api/admin/levels",
                "/api/admin/challenges", f"{LMS_ADMIN}/courses", f"{LMS_ADMIN}/analytics"):
        assert c.get(url).status_code == 403, url
    assert c.post(f"{LMS_ADMIN}/courses", json={"title": "Nope"}).status_code == 403
    assert c.post("/api/admin/challenges", json=NEW_CHALLENGE).status_code == 403
    perms = c.get("/api/auth/me").json()["permissions"]
    assert "idea:create" in perms and "course:enrol" in perms and "course:create" not in perms


# ------------------------------------------------------------------ Innovation admin
def test_innovation_admin_can_author_publish_and_see_ideas_but_not_users_or_security():
    c = login(*PETER)
    created = c.post(f"{LMS_ADMIN}/courses", json={"title": "Role test course (innovation admin)"})
    assert created.status_code == 201, created.text
    cid = created.json()["id"]
    try:
        assert c.get(f"{LMS_ADMIN}/analytics").status_code == 200
        assert c.get("/api/admin/ideas").status_code == 200
        assert c.get("/api/admin/levels").status_code == 200
        assert c.get("/api/admin/challenges").status_code == 200
        # Not theirs to touch
        assert c.get("/api/admin/users").status_code == 403
        assert c.get("/api/admin/activity").status_code == 403
        assert c.get("/api/admin/security/overview").status_code == 403
        assert c.post("/api/admin/users", json={"name": "X Y", "email": "x@y.com"}).status_code == 403
    finally:
        _delete_course(cid)
        with SessionLocal() as db:
            db.execute(delete(ActivityLog).where(ActivityLog.entity_type == "course", ActivityLog.entity_id == cid))
            db.commit()


# ------------------------------------------------------------------ IT admin
def test_it_admin_sees_security_but_not_ideas_content_or_user_management():
    c = login(*IT)
    assert c.get("/api/admin/security/overview").status_code == 200
    assert c.get("/api/admin/security/events").status_code == 200
    assert c.get("/api/admin/security/accounts").status_code == 200
    assert c.get("/api/admin/security/events/export.csv").status_code == 200
    for url in ("/api/admin/ideas", "/api/admin/overview", "/api/admin/users", "/api/admin/activity",
                "/api/admin/levels", "/api/admin/challenges", f"{LMS_ADMIN}/courses", f"{LMS_ADMIN}/analytics"):
        assert c.get(url).status_code == 403, url
    assert c.post(f"{LMS_ADMIN}/courses", json={"title": "Nope"}).status_code == 403


def test_security_log_contains_only_security_events():
    items = login(*IT).get("/api/admin/security/events?limit=200").json()["items"]
    assert items and all(i["action"].startswith(("auth.", "admin.")) for i in items)
    assert not any(i["action"].startswith(("idea.", "learning.", "academy.")) for i in items)


def test_it_admin_can_unlock_and_reset_employees_but_not_stronger_accounts():
    it = login(*IT)
    alex = user_id(ALEX[0])
    with SessionLocal() as db:
        u = db.get(User, alex)
        from datetime import datetime, timedelta
        u.locked_until, u.failed_attempts = datetime.now() + timedelta(minutes=10), 3
        db.commit()
    assert it.post(f"/api/admin/security/accounts/{alex}/unlock").status_code == 200
    with SessionLocal() as db:
        u = db.get(User, alex)
        assert u.locked_until is None and u.failed_attempts == 0
    # A Super admin account is off limits for every IT action.
    sa = user_id("admin@example.com")
    for action in ("unlock", "reset-password", "sign-out"):
        assert it.post(f"/api/admin/security/accounts/{sa}/{action}").status_code == 403, action
    # An Innovation admin may be unlocked, but never have a password issued by IT.
    peter = user_id(PETER[0])
    assert it.post(f"/api/admin/security/accounts/{peter}/unlock").status_code == 200
    assert it.post(f"/api/admin/security/accounts/{peter}/reset-password").status_code == 403
    # IT cannot change roles or create accounts.
    assert it.put(f"/api/admin/users/{alex}", json={"role": "SuperAdmin"}).status_code == 403


# ------------------------------------------------------------------ Super admin
def test_super_admin_has_everything():
    c = admin_client()
    for url in ("/api/admin/users", "/api/admin/activity", "/api/admin/ideas", "/api/admin/security/overview",
                "/api/admin/levels", "/api/admin/challenges", f"{LMS_ADMIN}/analytics", f"{LMS_ADMIN}/courses"):
        assert c.get(url).status_code == 200, url


def test_the_last_super_admin_cannot_be_demoted_or_deactivated():
    c = admin_client()
    me = user_id("admin@example.com")
    assert c.put(f"/api/admin/users/{me}", json={"role": "Employee"}).status_code == 409
    assert c.put(f"/api/admin/users/{me}", json={"is_active": False}).status_code == 409


def test_changing_a_role_is_logged_and_signs_the_person_out():
    c = admin_client()
    alex = user_id(ALEX[0])
    victim = login(*ALEX)
    assert victim.get("/api/auth/me").status_code == 200
    try:
        assert c.put(f"/api/admin/users/{alex}", json={"role": "ITAdmin"}).status_code == 200
        assert victim.get("/api/auth/me").status_code == 401           # sessions revoked
        log = c.get("/api/admin/activity?category=admin&action=admin.role_changed").json()["items"]
        assert log and "Alex Mwangi" in log[0]["summary"]
    finally:
        assert c.put(f"/api/admin/users/{alex}", json={"role": "Employee"}).status_code == 200
        with SessionLocal() as db:
            db.execute(delete(ActivityLog).where(ActivityLog.action == "admin.role_changed",
                                                 ActivityLog.entity_id == alex))
            db.commit()


# ------------------------------------------------------------------ challenges
def test_challenge_needs_super_admin_approval_before_employees_see_it():
    peter, admin, alex = login(*PETER), admin_client(), login(*ALEX)
    created = peter.post("/api/admin/challenges", json=NEW_CHALLENGE)
    assert created.status_code == 201, created.text
    cid = created.json()["id"]
    try:
        assert created.json()["approval_status"] == "Pending"
        titles = lambda c: [x["title"] for x in c.get("/api/challenges").json()["items"]]
        assert NEW_CHALLENGE["title"] not in titles(alex)
        assert alex.get(f"/api/challenges/{cid}").status_code == 404
        assert peter.get(f"/api/challenges/{cid}").status_code == 200           # the author can see it
        assert peter.post(f"/api/admin/challenges/{cid}/approve").status_code == 403   # not theirs to approve
        assert admin.post(f"/api/admin/challenges/{cid}/reject", json={"note": ""}).status_code == 422
        assert admin.post(f"/api/admin/challenges/{cid}/approve", json={}).status_code == 200
        assert NEW_CHALLENGE["title"] in titles(alex)
        assert peter.put(f"/api/admin/challenges/{cid}", json=NEW_CHALLENGE).status_code == 409   # live now
    finally:
        _cleanup_challenge(cid)


def test_rejected_challenge_stays_hidden_and_can_be_fixed_and_resubmitted():
    peter, admin, alex = login(*PETER), admin_client(), login(*ALEX)
    cid = peter.post("/api/admin/challenges", json=NEW_CHALLENGE).json()["id"]
    try:
        assert admin.post(f"/api/admin/challenges/{cid}/reject", json={"note": "Too vague, add detail."}).status_code == 200
        assert alex.get(f"/api/challenges/{cid}").status_code == 404
        fixed = peter.put(f"/api/admin/challenges/{cid}", json={**NEW_CHALLENGE, "background": "More detail."})
        assert fixed.status_code == 200 and fixed.json()["approval_status"] == "Pending"
    finally:
        _cleanup_challenge(cid)


def test_super_admin_challenges_go_live_immediately():
    admin, alex = admin_client(), login(*ALEX)
    created = admin.post("/api/admin/challenges", json=NEW_CHALLENGE)
    assert created.status_code == 201 and created.json()["approval_status"] == "Approved"
    cid = created.json()["id"]
    try:
        assert alex.get(f"/api/challenges/{cid}").status_code == 200
    finally:
        _cleanup_challenge(cid)


def test_challenge_validation_names_each_problem():
    r = login(*PETER).post("/api/admin/challenges", json={"title": "x"})
    assert r.status_code == 422
    errors = r.json()["detail"]["errors"]
    assert {"title", "how_might_we", "source", "sponsor", "horizon"} <= set(errors)


# ------------------------------------------------------------------ levels
@pytest.fixture
def reset_alex_level():
    yield
    with SessionLocal() as db:
        alex = user_id(ALEX[0])
        db.execute(delete(LevelChange).where(LevelChange.user_id == alex))
        db.get(User, alex).level = "Explorer"
        db.execute(delete(ActivityLog).where(ActivityLog.action == "admin.level_changed",
                                             ActivityLog.entity_id == alex))
        db.commit()


def test_innovation_admin_promotes_one_level_at_a_time_with_a_reason(reset_alex_level):
    peter, alex_id = login(*PETER), user_id(ALEX[0])
    assert peter.post(f"/api/admin/levels/{alex_id}", json={"level": "Associate", "reason": "short"}).status_code == 422
    skip = peter.post(f"/api/admin/levels/{alex_id}", json={"level": "Practitioner", "reason": "Completed courses well"})
    assert skip.status_code == 403
    ok = peter.post(f"/api/admin/levels/{alex_id}", json={"level": "Associate", "reason": "Completed Problem Definition"})
    assert ok.status_code == 200 and ok.json()["level"] == "Associate"
    mine = login(*ALEX).get("/api/levels/me").json()
    assert mine["level"] == "Associate" and mine["next_level"] == "Practitioner"
    assert mine["history"][0]["reason"] == "Completed Problem Definition"
    # Moving down needs a Super admin
    down = peter.post(f"/api/admin/levels/{alex_id}", json={"level": "Explorer", "reason": "Entered by mistake"})
    assert down.status_code == 403
    assert admin_client().post(f"/api/admin/levels/{alex_id}",
                               json={"level": "Explorer", "reason": "Entered by mistake"}).status_code == 200


def test_nobody_changes_their_own_level(reset_alex_level):
    peter_id = user_id(PETER[0])
    r = login(*PETER).post(f"/api/admin/levels/{peter_id}", json={"level": "Associate", "reason": "I deserve it surely"})
    assert r.status_code == 409


# ------------------------------------------------------------------ audit trail
def test_academy_activity_is_audited():
    admin = admin_client()
    created = admin.post(f"{LMS_ADMIN}/courses", json={"title": "Audit trail course (test)",
                                                       "summary": "Used by the automated tests."})
    assert created.status_code == 201
    cid = created.json()["id"]
    alex_id = user_id(ALEX[0])
    try:
        _, lesson_id = _add_lesson(cid)
        _publish(cid)
        alex = login(*ALEX)
        assert alex.post(f"/api/lms/courses/{cid}/enrol").status_code == 201
        done = alex.post(f"/api/lms/lessons/{lesson_id}/complete", json={})
        assert done.status_code == 200, done.text
        alex.post(f"/api/lms/lessons/{lesson_id}/complete", json={})

        log = admin.get("/api/admin/activity?category=academy&limit=50").json()["items"]
        mine = [a["action"] for a in log if a["user"] and a["user"]["id"] == alex_id
                and a["entity_id"] in (cid, lesson_id) or a["action"] == "academy.certificate_earned"
                and a["user"] and a["user"]["id"] == alex_id]
        assert mine.count("academy.course_enrolled") == 1
        assert mine.count("academy.lesson_completed") == 1
        assert mine.count("academy.course_completed") == 1
        assert "academy.certificate_earned" in mine
        authoring = [a["action"] for a in admin.get("/api/admin/activity?category=admin&limit=50").json()["items"]]
        assert "admin.course_created" in authoring and "admin.course_published" in authoring
    finally:
        _delete_course(cid)
        with SessionLocal() as db:
            db.execute(delete(ActivityLog).where(ActivityLog.user_id == alex_id,
                                                 ActivityLog.category == "academy"))
            db.execute(delete(ActivityLog).where(ActivityLog.entity_type.in_(["course", "lesson", "certificate"]),
                                                 ActivityLog.category.in_(["admin", "academy"]),
                                                 ActivityLog.entity_id.in_([cid, lesson_id])))
            db.commit()
