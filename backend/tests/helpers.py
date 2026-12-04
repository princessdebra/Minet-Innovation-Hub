"""Shared sign-in helpers. Tests run against the seeded database (python init_db.py --reset)."""
import os

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import SessionLocal
from app.main import app
from app.models import User
from app.security import hash_password

# Passwords follow DEMO_USER_PASSWORD and ADMIN_PASSWORD when set (as in Docker), else the README defaults.
_DEMO = os.environ.get("DEMO_USER_PASSWORD", "Innovate2026")
ALEX = ("alex.mwangi@example.com", _DEMO)           # Employee
PETER = ("peter.mutua@example.com", _DEMO)         # InnovationAdmin
AMINA = ("amina.hassan@example.com", _DEMO)        # InnovationAdmin
IT = ("it.admin@example.com", _DEMO)                # ITAdmin
ADMIN = (os.environ.get("ADMIN_EMAIL", "admin@example.com"), os.environ.get("ADMIN_PASSWORD", "Admin2026Minet"))             # SuperAdmin


def login(email: str, password: str) -> TestClient:
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return c


def reset_admin() -> None:
    """Put the seeded admin back to its first-run state (temporary password, must change)."""
    with SessionLocal() as db:
        a = db.scalar(select(User).where(User.email == ADMIN[0]))
        a.password_hash, a.must_change_password = hash_password(ADMIN[1]), True
        a.failed_attempts, a.locked_until = 0, None
        db.commit()


def admin_client() -> TestClient:
    """Signed-in Innovation Admin without the forced password change (restored by conftest)."""
    with SessionLocal() as db:
        a = db.scalar(select(User).where(User.email == ADMIN[0]))
        a.must_change_password, a.failed_attempts, a.locked_until = False, 0, None
        db.commit()
    return login(*ADMIN)


def user_id(email: str) -> int:
    with SessionLocal() as db:
        return db.scalar(select(User.id).where(User.email == email))
