"""Smoke tests against the real MySQL database. Run `python init_db.py --reset` first.

    pytest -q

The tests clean up after themselves where they can. Run `python init_db.py --reset`
afterwards if you want a pristine demo.
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.db import SessionLocal
from app.main import app
from app.models import ActivityLog, AuthSession, Idea, MentorRequest, User, UserPathProgress
from helpers import ADMIN, ALEX, admin_client, login, reset_admin, user_id as _uid


@pytest.fixture(scope="module")
def alex():
    return login(*ALEX)


def get(c, path):
    r = c.get(path)
    assert r.status_code == 200, (path, r.status_code, r.text)
    return r.json()


def _uid(email):
    with SessionLocal() as db:
        return db.scalar(select(User.id).where(User.email == email))


def admin_client():
    """Admin session without the forced password change (state is restored after the run)."""
    with SessionLocal() as db:
        a = db.scalar(select(User).where(User.email == ADMIN[0]))
        a.must_change_password = False
        db.commit()
    return login(*ADMIN)


# ---------- authentication ----------
def test_requires_sign_in():
    c = TestClient(app)
    assert c.get("/api/health").status_code == 200
    for path in ("/api/home", "/api/reference", "/api/workspace", "/api/admin/overview"):
        assert c.get(path).status_code == 401, path


def test_wrong_password_and_unknown_email_look_the_same():
    c = TestClient(app)
    a = c.post("/api/auth/login", json={"email": ALEX[0], "password": "nope-nope-1"})
    b = c.post("/api/auth/login", json={"email": "nobody@example.com", "password": "nope-nope-1"})
    assert a.status_code == b.status_code == 401 and a.json() == b.json()


def test_lockout_after_repeated_failures():
    email = "linet.achieng@example.com"
    c = TestClient(app)
    try:
        for _ in range(5):
            assert c.post("/api/auth/login", json={"email": email, "password": "wrong-pass-1"}).status_code == 401
        # Even the right password is refused while locked, and the answer is the same generic one,
        # so it never reveals that the account exists or is locked.
        blocked = c.post("/api/auth/login", json={"email": email, "password": ALEX[1]})
        assert blocked.status_code == 401 and "Incorrect email or password" in blocked.json()["detail"]
        with SessionLocal() as db:
            assert db.scalar(select(User).where(User.email == email)).locked_until is not None
    finally:
        with SessionLocal() as db:
            u = db.scalar(select(User).where(User.email == email))
            u.failed_attempts, u.locked_until = 0, None
            db.commit()


def test_user_cannot_open_admin(alex):
    assert alex.get("/api/admin/overview").status_code == 403
    assert alex.get("/api/admin/users").status_code == 403


# ---------- app behaviour as a normal user ----------
def test_me_and_reference(alex):
    me = get(alex, "/api/auth/me")
    assert me["name"] == "Alex Mwangi" and me["role"] == "Employee" and "admin:access" not in me["permissions"]
    ref = get(alex, "/api/reference")
    assert [h["name"] for h in ref["horizons"]] == ["Core", "Adjacent", "Transformational"]
    assert len(ref["innovation_types"]) == 10 and len(ref["stages"]) == 4


def test_home_matches_wireframe(alex):
    h = get(alex, "/api/home")["tiles"]
    assert h["ideas"]["count"] >= 2 and h["experiments"]["count"] == 2
    assert h["experiments"]["next_review"] == "18 Nov"
    # Learning shows real courses only, never the sample learning paths.
    assert "path" not in h["learning"]["in_progress_text"]
    assert h["learning"]["title"] != "Understand customer needs and opportunities"
    assert h["next_actions"]["count"] == len(h["next_actions"]["items"]) >= 2


def test_leaderboards_exclude_admin(alex):
    for tab in ("learning", "ideas"):
        lb = get(alex, f"/api/leaderboard?tab={tab}")
        assert lb["total"] == 10 and all(e["name"] not in ("Super Admin", "IT Admin") for e in lb["entries"])
    assert get(alex, "/api/leaderboard?tab=ideas")["me"]["rank"] == 8


def test_learning_leaderboard_counts_finished_academy_courses(alex):
    """The learning tab ranks real course completions, not the old sample learning paths."""
    import uuid
    from datetime import datetime
    from app.lms_models import Course, Enrollment
    made = []
    with SessionLocal() as db:
        owner = db.scalar(select(User.id).where(User.role == "InnovationAdmin").order_by(User.id))
        users = {n: db.scalar(select(User.id).where(User.name == n)) for n in ("Wanjiku Otieno", "Brian Kamau")}
        for status in ("published", "published", "draft"):
            c = Course(slug=f"tmp-lb-{uuid.uuid4().hex[:10]}", title="Leaderboard test", owner_id=owner, status=status)
            db.add(c)
            db.flush()
            made.append(c.id)
        a, b, draft = made
        now = datetime.now()
        for uid, cid in ((users["Wanjiku Otieno"], a), (users["Wanjiku Otieno"], b),
                         (users["Brian Kamau"], a), (users["Brian Kamau"], draft)):
            db.add(Enrollment(user_id=uid, course_id=cid, status="completed", progress_percent=100, completed_at=now))
        db.commit()
    try:
        lb = get(alex, "/api/leaderboard?tab=learning")
        assert lb["column_label"] == "Completed courses"
        assert [(e["name"], e["value"]) for e in lb["entries"][:2]] == [("Wanjiku Otieno", 2), ("Brian Kamau", 1)]
        # Alex has finished nothing, and the sample learning paths no longer count.
        assert lb["me"]["value"] == 0 and lb["me"]["summary"].endswith("0 completed courses")
        assert lb["total"] == 10
    finally:
        with SessionLocal() as db:
            db.execute(delete(Enrollment).where(Enrollment.course_id.in_(made)))
            db.execute(delete(Course).where(Course.id.in_(made)))
            db.commit()


def test_challenge_filters(alex):
    assert get(alex, "/api/challenges")["total"] == 5
    assert get(alex, "/api/challenges?horizon=Core")["total"] == 2
    assert get(alex, "/api/challenges?source=Partners&horizon=Adjacent")["total"] == 1
    assert get(alex, "/api/challenges?search=zzzz")["total"] == 0
    assert get(alex, "/api/challenges/1")["title"] == "Improve claims experience"


def test_idea_draft_submit_and_audit_trail(alex):
    bad = alex.post("/api/ideas", json={"title": "x", "submit": True})
    assert bad.status_code == 422 and "problem" in bad.json()["detail"]["errors"]
    before = get(alex, "/api/home")["tiles"]["ideas"]["count"]
    draft = alex.post("/api/ideas", json={"title": "Test draft idea"})
    assert draft.status_code == 201 and draft.json()["reference_id"] is None
    did = draft.json()["id"]
    payload = {"title": "Test draft idea", "problem": "Colleagues repeat the same step twice.",
               "solution": "Remove the repeated step.", "expected_value": "Faster work",
               "horizon": "Core", "type_ids": [4], "submit": True}
    done = alex.put(f"/api/ideas/{did}", json=payload)
    assert done.status_code == 200 and done.json()["reference_id"].startswith("IDEA-")
    assert get(alex, "/api/home")["tiles"]["ideas"]["count"] == before + 1
    assert alex.put(f"/api/ideas/{did}", json=payload).status_code == 409
    assert get(alex, "/api/leaderboard?tab=ideas")["me"]["value"] == 3

    admin = admin_client()
    log = get(admin, f"/api/admin/activity?user_id={_uid(ALEX[0])}&category=idea")
    actions = [a["action"] for a in log["items"][:3]]
    assert "idea.submitted" in actions and "idea.draft_saved" in actions
    with SessionLocal() as db:
        db.execute(delete(ActivityLog).where(ActivityLog.entity_type == "idea", ActivityLog.entity_id == did))
        db.delete(db.get(Idea, did))
        db.commit()


def test_learning_progress_and_logging(alex):
    assert get(alex, "/api/learning/paths/1")["percent"] == 40
    r = alex.post("/api/learning/paths/1/complete-next")
    assert r.status_code == 200 and r.json()["percent"] == 60
    with SessionLocal() as db:
        db.get(UserPathProgress, (_uid(ALEX[0]), 1)).completed_modules = 2
        db.commit()
    assert get(alex, "/api/learning")["continue"]["percent"] == 40


def test_impact_rule_and_library(alex):
    imp = get(alex, "/api/impact")
    assert imp["validation"]["status"] == "NOT VALIDATED"
    assert [s["value"] for s in imp["strip"]] == [86, 12, 4, None]
    assert alex.get("/api/library/nope").status_code == 404


def test_search_mentor_and_community(alex):
    assert any(r["type"] == "Challenge" for r in get(alex, "/api/search?q=claims")["results"])
    created = alex.post("/api/mentor-requests", json={"area": "Data", "message": "Hi"})
    assert created.status_code == 201
    assert alex.post("/api/community/join").json()["joined"] is True
    assert alex.post("/api/community/leave").json()["joined"] is False
    with SessionLocal() as db:
        db.delete(db.get(MentorRequest, created.json()["id"]))
        db.commit()


# ---------- admin ----------
def test_admin_flow():
    created_ids = []
    reset_admin()
    try:
        c = TestClient(app)
        r = c.post("/api/auth/login", json={"email": ADMIN[0], "password": ADMIN[1]})
        assert r.status_code == 200 and r.json()["must_change_password"] is True
        assert c.get("/api/home").status_code == 403                      # blocked until password changed
        weak = c.post("/api/auth/change-password", json={"current_password": ADMIN[1], "new_password": "short"})
        assert weak.status_code == 422
        ok = c.post("/api/auth/change-password", json={"current_password": ADMIN[1], "new_password": "Minet#Portal2027x"})
        assert ok.status_code == 200 and ok.json()["must_change_password"] is False

        ov = get(c, "/api/admin/overview")
        assert ov["stats"]["users_total"] == 10 and len(ov["series"]) == 14
        assert get(c, "/api/admin/users")["items"]

        made = c.post("/api/admin/users", json={"name": "Test Person", "email": "test.person@example.com", "role": "Employee"})
        assert made.status_code == 201
        created_ids.append(made.json()["user"]["id"])
        temp = made.json()["temporary_password"]
        assert c.post("/api/admin/users", json={"name": "Test Person", "email": "test.person@example.com"}).status_code == 422

        newbie = TestClient(app)
        r = newbie.post("/api/auth/login", json={"email": "test.person@example.com", "password": temp})
        assert r.status_code == 200 and r.json()["must_change_password"] is True
        assert newbie.get("/api/home").status_code == 403
        assert newbie.post("/api/auth/change-password",
                           json={"current_password": temp, "new_password": "Brand-new-pass9"}).status_code == 200
        assert newbie.get("/api/home").status_code == 200
        assert newbie.get("/api/admin/overview").status_code == 403

        log = get(c, "/api/admin/activity?q=Test Person")
        assert any(a["action"] == "admin.user_created" for a in log["items"])
        assert not any(temp in a["summary"] for a in log["items"])

        uid = created_ids[0]
        assert c.put(f"/api/admin/users/{uid}", json={"is_active": False}).status_code == 200
        assert newbie.get("/api/home").status_code == 401
        assert TestClient(app).post("/api/auth/login", json={"email": "test.person@example.com",
                                                             "password": "Brand-new-pass9"}).status_code == 401
        assert c.put(f"/api/admin/users/{uid}", json={"is_active": True}).status_code == 200
        reset = c.post(f"/api/admin/users/{uid}/reset-password")
        assert reset.status_code == 200 and reset.json()["temporary_password"]

        me_id = _uid(ADMIN[0])
        assert c.put(f"/api/admin/users/{me_id}", json={"is_active": False}).status_code == 409
        assert c.put(f"/api/admin/users/{me_id}", json={"role": "Employee"}).status_code == 409

        assert get(c, "/api/admin/activity?category=auth&limit=5")["total"] > 0
        csv = c.get("/api/admin/activity/export.csv")
        assert csv.status_code == 200 and csv.text.startswith("time,user,email,action,summary,ip")
        ideas = get(c, "/api/admin/ideas")["items"]
        assert len(ideas) >= 40
        assert get(c, f"/api/admin/ideas/{ideas[0]['id']}")["title"] == ideas[0]["title"]
        detail = get(c, f"/api/admin/users/{_uid(ALEX[0])}")
        assert detail["user"]["name"] == "Alex Mwangi" and len(detail["ideas"]) >= 2
    finally:
        with SessionLocal() as db:
            for uid in created_ids:
                db.execute(delete(ActivityLog).where(ActivityLog.user_id == uid))
                db.execute(delete(ActivityLog).where(ActivityLog.entity_type == "user", ActivityLog.entity_id == uid))
                db.execute(delete(AuthSession).where(AuthSession.user_id == uid))
                db.execute(delete(User).where(User.id == uid))
            db.commit()
        reset_admin()


def test_validated_property_needs_all_three():
    from app.models import ImpactMetric
    m = ImpactMetric(name="x", evidence="e", benefits_owner="o", measurement_period="")
    assert m.validated is False
    m.measurement_period = "Q1"
    assert m.validated is True
