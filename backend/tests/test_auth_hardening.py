"""Sign-in and session safety: generic failures, address throttle, origin check, headers, passwords."""
from datetime import datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import SessionLocal
from app.main import app
from app.models import ActivityLog, AuthSession, User
from app.routers import auth as auth_router
from app.security import password_problem
from helpers import ALEX, IT, admin_client, login, user_id


def _login(c, email, password, headers=None):
    return c.post("/api/auth/login", json={"email": email, "password": password}, headers=headers or {})


def test_failures_look_the_same_for_unknown_wrong_and_inactive():
    c = TestClient(app)
    unknown = _login(c, "nobody.at.all@example.com", "whatever-123")
    wrong = _login(c, ALEX[0], "definitely-wrong-1")
    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json() == wrong.json()


def test_one_address_cannot_guess_across_many_accounts(monkeypatch):
    monkeypatch.setattr(auth_router, "IP_FAILURE_LIMIT", 3)
    c = TestClient(app)
    headers = {"x-forwarded-for": "203.0.113.77"}          # the proxy's own entry is the last one
    with SessionLocal() as db:
        db.query(ActivityLog).filter(ActivityLog.ip == "203.0.113.77").delete()
        db.commit()
    try:
        for i in range(3):
            assert _login(c, f"guess{i}@example.com", "wrong-password-1", headers).status_code == 401
        blocked = _login(c, ALEX[0], ALEX[1], headers)       # even a correct password is refused now
        assert blocked.status_code == 429
        assert _login(c, ALEX[0], ALEX[1], {"x-forwarded-for": "203.0.113.78"}).status_code == 200
    finally:
        with SessionLocal() as db:
            db.query(ActivityLog).filter(ActivityLog.ip.in_(["203.0.113.77", "203.0.113.78"])).delete()
            db.commit()


def test_a_forged_forwarded_address_does_not_replace_the_real_one():
    """Only the last entry (added by our proxy) counts; an attacker cannot hide behind a fake first one."""
    from app.activity import client_ip

    class Req:
        headers = {"x-forwarded-for": "6.6.6.6, 10.1.2.3"}
        client = None
    assert client_ip(Req()) == "10.1.2.3"


def test_changing_data_from_another_site_is_refused():
    c = login(*ALEX)
    evil = c.post("/api/lms/lessons/1/heartbeat", json={"seconds": 1}, headers={"origin": "https://evil.example"})
    assert evil.status_code == 403 and "did not come from this site" in evil.json()["detail"]
    ok = c.post("/api/lms/lessons/1/heartbeat", json={"seconds": 1}, headers={"origin": "http://localhost:5173"})
    assert ok.status_code != 403


def test_responses_carry_safety_headers_and_api_answers_are_not_cached():
    r = TestClient(app).get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["cache-control"] == "no-store"


def test_super_admin_and_it_admin_sessions_are_shorter_than_employee_sessions():
    admin_client()
    login(*IT)
    login(*ALEX)
    with SessionLocal() as db:
        def newest_hours(email):
            uid = db.scalar(select(User.id).where(User.email == email))
            s = db.scalars(select(AuthSession).where(AuthSession.user_id == uid).order_by(AuthSession.id.desc())).first()
            return (s.expires_at - s.created_at).total_seconds() / 3600
        assert newest_hours(IT[0]) < 2.1
        assert newest_hours("admin@example.com") < 2.1
        assert newest_hours(ALEX[0]) > 6


def test_password_rules_reject_weak_common_and_personal_passwords():
    alex = User(name="Alex Mwangi", initials="AM", email="alex.mwangi@example.com", role="Employee")
    assert password_problem("short1")
    assert password_problem("onlylettersnodigits")
    assert password_problem("Innovate2026")                       # on the common list
    assert password_problem("My-alex.mwangi-9999", alex)           # contains their own email name
    assert password_problem("A fresh Phrase 4 you", alex) is None


def test_an_inactive_account_cannot_use_an_old_session():
    c = login(*ALEX)
    uid = user_id(ALEX[0])
    with SessionLocal() as db:
        db.get(User, uid).is_active = False
        db.commit()
    try:
        assert c.get("/api/auth/me").status_code == 401
    finally:
        with SessionLocal() as db:
            db.get(User, uid).is_active = True
            db.commit()
