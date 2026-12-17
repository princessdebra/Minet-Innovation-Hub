"""Active Directory sign-in: provisioning, matching, failures. The directory itself is faked."""
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import ad_auth
from app.db import SessionLocal
from app.main import app
from app.routers.auth import AD_EMAIL_DOMAIN
from app.models import User

OK = lambda u: {"success": True, "message": "ok", "username": u, "user": "x"}


def _cleanup(email):
    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.email == email))
        if u:
            from app.models import ActivityLog, AuthSession
            for m in (AuthSession, ActivityLog):
                for r in db.scalars(select(m).where(m.user_id == u.id)):
                    db.delete(r)
            db.delete(u)
            db.commit()


def test_first_ad_sign_in_creates_an_employee(monkeypatch):
    email = "wanjikuj" + AD_EMAIL_DOMAIN
    _cleanup(email)
    monkeypatch.setattr(ad_auth, "authenticate", lambda u, p: OK(u))
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"email": "WanjikuJ", "password": "whatever"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["email"] == email and body["role"] == "Employee" and body["name"] == "Wanjiku J"
    assert body["must_change_password"] is False
    assert c.get("/api/auth/me").status_code == 200
    _cleanup(email)


def test_wrong_ad_password_is_rejected(monkeypatch):
    monkeypatch.setattr(ad_auth, "authenticate", lambda u, p: {"success": False, "message": "Invalid username or password."})
    r = TestClient(app).post("/api/auth/login", json={"email": "someone.else", "password": "bad"})
    assert r.status_code == 401


def test_directory_down_gives_503_not_a_wrong_password(monkeypatch):
    monkeypatch.setattr(ad_auth, "authenticate", lambda u, p: {"success": False, "unavailable": True, "message": "x"})
    r = TestClient(app).post("/api/auth/login", json={"email": "someone.else", "password": "pw"})
    assert r.status_code == 503


def test_deactivated_account_cannot_sign_in_even_with_a_valid_ad_password(monkeypatch):
    email = "gone.person" + AD_EMAIL_DOMAIN
    _cleanup(email)
    with SessionLocal() as db:
        db.add(User(name="Gone Person", initials="GP", email=email, role="Employee", is_active=False))
        db.commit()
    monkeypatch.setattr(ad_auth, "authenticate", lambda u, p: OK(u))
    assert TestClient(app).post("/api/auth/login", json={"email": "gone.person", "password": "x"}).status_code == 401
    _cleanup(email)


def test_existing_account_keeps_its_role(monkeypatch):
    email = "peter.admin" + AD_EMAIL_DOMAIN
    _cleanup(email)
    with SessionLocal() as db:
        db.add(User(name="Peter Admin", initials="PA", email=email, role="InnovationAdmin", must_change_password=True))
        db.commit()
    monkeypatch.setattr(ad_auth, "authenticate", lambda u, p: OK(u))
    r = TestClient(app).post("/api/auth/login", json={"email": "peter.admin", "password": "x"})
    assert r.status_code == 200 and r.json()["role"] == "InnovationAdmin"
    assert r.json()["must_change_password"] is False
    _cleanup(email)


def test_local_accounts_still_sign_in_with_a_full_email():
    from helpers import ALEX, login
    assert login(*ALEX).get("/api/auth/me").status_code == 200


def test_ad_module_rejects_domain_suffix_and_empty_input(monkeypatch):
    monkeypatch.setattr(ad_auth, "AD_SERVER", "ad.example.test")
    monkeypatch.setattr(ad_auth, "AD_DOMAIN", "@example.test")
    assert not ad_auth.authenticate("a@b.c", "pw")["success"]
    assert not ad_auth.authenticate("", "pw")["success"]


def test_username_matches_an_account_with_a_different_email(monkeypatch):
    email = "someone.long@minet.co.ke"
    _cleanup(email)
    with SessionLocal() as db:
        db.add(User(name="Someone Long", initials="SL", email=email, role="InnovationAdmin", ad_username="longs"))
        db.commit()
    monkeypatch.setattr(ad_auth, "authenticate", lambda u, p: OK(u))
    r = TestClient(app).post("/api/auth/login", json={"email": "LongS", "password": "x"})
    assert r.status_code == 200 and r.json()["email"] == email and r.json()["role"] == "InnovationAdmin"
    _cleanup(email)


def test_admin_can_set_a_username_and_duplicates_are_refused():
    from helpers import admin_client
    c = admin_client()
    items = c.get("/api/admin/users").json()["items"]
    a = next(u for u in items if u["email"] == "alex.mwangi@example.com")
    b = next(u for u in items if u["email"] == "peter.mutua@example.com")
    assert c.put(f"/api/admin/users/{a['id']}", json={"ad_username": "MwangiA"}).status_code == 200
    assert c.put(f"/api/admin/users/{b['id']}", json={"ad_username": "mwangia"}).status_code == 422
    assert c.put(f"/api/admin/users/{b['id']}", json={"ad_username": "bad@x.com"}).status_code == 422
    assert c.put(f"/api/admin/users/{a['id']}", json={"ad_username": ""}).status_code == 200


def test_unconfigured_directory_is_reported_as_unavailable(monkeypatch):
    monkeypatch.setattr(ad_auth, "AD_SERVER", "")
    r = ad_auth.authenticate("someone", "pw")
    assert r["success"] is False and r["unavailable"] is True
