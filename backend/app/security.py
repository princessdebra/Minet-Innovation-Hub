"""Authentication, sessions and role permissions.

Sign-in uses an email and password. Accounts are created by a Super admin, who shares a
temporary password that must be changed at first sign-in. Sessions are stored in the database
and sent as an HttpOnly cookie. Super admin and IT admin sessions are shorter.

Four roles:

  Employee         uses the Innovation Hub, submits ideas, takes courses and assessments
  InnovationAdmin  also creates and publishes Academy content, proposes challenges,
                   promotes people to the next level, sees all ideas and learning analytics
  ITAdmin          also sees the security log (sign-ins, failed attempts, lockouts, password
                   changes) and can unlock accounts and issue temporary passwords for employees.
                   Cannot see other people's ideas or manage content, and cannot change roles.
  SuperAdmin       everything: users and roles, approving challenges, all content and logs

Permission checks are always enforced server side. Several LMS protections do not depend on
roles at all and apply to everyone: learners cannot see unpublished courses, cannot read source
materials, never receive correct answers before submitting, and cannot write their own progress.
"""
import hashlib
import hmac
import os
import re
import secrets
from datetime import datetime, timedelta
from typing import Optional

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import get_db
from .models import AuthSession, User

SESSION_COOKIE = "hub_session"
SESSION_HOURS = int(os.getenv("SESSION_HOURS", "12"))
PRIVILEGED_SESSION_HOURS = int(os.getenv("PRIVILEGED_SESSION_HOURS", "2"))  # Super admin and IT admin
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"  # set true behind HTTPS
MAX_FAILED_ATTEMPTS = 5
LOCK_MINUTES = 15
PBKDF2_ROUNDS = 600_000

# --- Permission vocabulary -------------------------------------------------

# Innovation Hub actions every signed-in person may take.
HUB_PERMISSIONS = {
    "idea:create", "idea:update", "idea:delete",
    "learning:progress", "mentor:request", "community:join",
}
LEARNER_PERMISSIONS = HUB_PERMISSIONS | {
    "course:view", "course:enrol", "assessment:attempt", "certificate:view",
}
INNOVATION_ADMIN_PERMISSIONS = LEARNER_PERMISSIONS | {
    # Academy content
    "course:create", "course:edit", "course:material:upload", "course:generate", "course:import",
    "assessment:manage", "course:publish", "course:archive",
    "certificate:issue", "certificate:revoke", "analytics:view", "engagement:manage",
    # Innovation Hub
    "idea:view_all", "idea:review", "challenge:propose", "level:manage",
}
IT_ADMIN_PERMISSIONS = LEARNER_PERMISSIONS | {
    "security:view", "security:export", "security:unlock", "security:reset_password",
}
ALL_PERMISSIONS = INNOVATION_ADMIN_PERMISSIONS | IT_ADMIN_PERMISSIONS | {
    "admin:access", "user:manage", "challenge:approve", "activity:view_all", "level:set_any",
    "spend:approve",   # approve billable AI generation (video clips, images)
}

SUPER_ADMIN_ROLE = "SuperAdmin"
INNOVATION_ADMIN_ROLE = "InnovationAdmin"
IT_ADMIN_ROLE = "ITAdmin"
ADMIN_ROLE = SUPER_ADMIN_ROLE          # the role that must never be left without a holder
DEFAULT_ROLE = "Employee"

ROLE_PERMISSIONS: dict[str, set[str]] = {
    DEFAULT_ROLE: LEARNER_PERMISSIONS,
    INNOVATION_ADMIN_ROLE: INNOVATION_ADMIN_PERMISSIONS | {"admin:access"},
    IT_ADMIN_ROLE: IT_ADMIN_PERMISSIONS | {"admin:access"},
    SUPER_ADMIN_ROLE: {"*"} | ALL_PERMISSIONS,
}
ROLES = tuple(ROLE_PERMISSIONS)
PRIVILEGED_ROLES = (SUPER_ADMIN_ROLE, IT_ADMIN_ROLE)

# Roles an IT admin may act on (unlock, issue a temporary password, force sign-out).
# Never Super admins or other IT admins, so the role cannot be used to take over a stronger account.
IT_ADMIN_MANAGES = (DEFAULT_ROLE,)
IT_ADMIN_MAY_UNLOCK = (DEFAULT_ROLE, INNOVATION_ADMIN_ROLE)

# Shown on the admin console when choosing a role for someone.
ROLE_INFO = [
    {"value": DEFAULT_ROLE, "label": "Employee",
     "description": "Submits ideas, takes courses and earns certificates."},
    {"value": INNOVATION_ADMIN_ROLE, "label": "Innovation admin",
     "description": "Creates and publishes Academy content, proposes challenges, promotes people to the next level."},
    {"value": IT_ADMIN_ROLE, "label": "IT admin",
     "description": "Sees sign-ins, failed attempts, lockouts and password changes. Can unlock accounts and issue temporary passwords."},
    {"value": SUPER_ADMIN_ROLE, "label": "Super admin",
     "description": "Everything: users and roles, approving challenges, all content and logs."},
]

# The Academy levels, lowest first. A person starts at the first.
LEVELS = ("Explorer", "Associate", "Practitioner", "Champion")
DEFAULT_LEVEL = LEVELS[0]


def session_hours_for(user) -> int:
    return PRIVILEGED_SESSION_HOURS if user.role in PRIVILEGED_ROLES else SESSION_HOURS


# ---------- passwords ----------
def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), PBKDF2_ROUNDS).hex()
    return f"pbkdf2_sha256${PBKDF2_ROUNDS}${salt}${digest}"


def verify_password(password: str, stored: Optional[str]) -> bool:
    try:
        _, rounds, salt, digest = (stored or "").split("$")
        check = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(rounds)).hex()
        return hmac.compare_digest(check, digest)
    except ValueError:
        return False


_DUMMY_HASH = hash_password("not-a-real-password")  # keeps timing similar for unknown emails


def burn_password_check(password: str) -> None:
    verify_password(password, _DUMMY_HASH)


def generate_temp_password() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(12))
        if re.search(r"[a-z]", pw) and re.search(r"[A-Z]", pw) and re.search(r"\d", pw):
            return pw


# A short list of the passwords people choose most. Not exhaustive: length and mix matter more.
COMMON_PASSWORDS = {
    "password123", "password1234", "passw0rd123", "welcome123", "welcome2026", "minet12345", "minet2026",
    "qwerty12345", "letmein1234", "admin12345", "innovate2026", "changeme123", "iloveyou123", "abc123456789",
}


def password_problem(password: str, user: Optional[User] = None) -> Optional[str]:
    if len(password) < 10:
        return "Use at least 10 characters."
    if password.lower() in COMMON_PASSWORDS:
        return "That password is too common. Choose something less guessable."
    if user is not None:
        local = user.email.split("@")[0].lower()
        if len(local) >= 4 and local in password.lower():
            return "Do not include your email name in your password."
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "Include at least one letter and one number."
    return None


# ---------- sessions ----------
def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: Session, user: User, ip: Optional[str]) -> str:
    token = secrets.token_urlsafe(32)
    db.add(AuthSession(token_hash=_hash_token(token), user_id=user.id, ip=ip,
                       expires_at=datetime.now() + timedelta(hours=session_hours_for(user))))
    return token


def revoke_sessions(db: Session, user_id: int) -> None:
    for s in db.scalars(select(AuthSession).where(AuthSession.user_id == user_id, AuthSession.revoked.is_(False))):
        s.revoked = True


def permissions_for(user: User) -> list[str]:
    return sorted(ROLE_PERMISSIONS.get(user.role, set()))


def has_permission(user: User, permission: str) -> bool:
    granted = ROLE_PERMISSIONS.get(user.role, set())
    return "*" in granted or permission in granted


# ---------- request dependencies ----------
def get_session_user(request: Request, db: Session = Depends(get_db)) -> User:
    """Signed-in user, even if they still have to change a temporary password."""
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise HTTPException(401, "Not signed in")
    sess = db.scalar(select(AuthSession).where(AuthSession.token_hash == _hash_token(token)))
    if not sess or sess.revoked or sess.expires_at < datetime.now():
        raise HTTPException(401, "Your session has expired. Please sign in again.")
    user = db.get(User, sess.user_id)
    if not user or not user.is_active:
        raise HTTPException(401, "This account is not active.")
    request.state.session = sess
    return user


def get_current_user(user: User = Depends(get_session_user)) -> User:
    if user.must_change_password:
        raise HTTPException(403, "Please change your temporary password first.")
    return user


def _log_denied(request: Request, user: User, permission: str) -> None:
    """Keep a record of every refused action, so repeated attempts can be noticed."""
    from .activity import client_ip
    from .db import SessionLocal
    from .models import ActivityLog
    try:
        with SessionLocal() as db:
            db.add(ActivityLog(
                user_id=user.id, actor_email=user.email, action="security.access_denied",
                category="security", ip=client_ip(request),
                summary=f"Refused {request.method} {request.url.path[:200]} (needs {permission})"))
            db.commit()
    except Exception:  # noqa: BLE001 - never let logging change the answer
        pass


def require_permission(permission: str):
    def dependency(request: Request, user: User = Depends(get_current_user)) -> User:
        if not has_permission(user, permission):
            _log_denied(request, user, permission)
            raise HTTPException(403, f"Missing permission: {permission}")
        return user
    return dependency


require_admin = require_permission("admin:access")
require_super_admin = require_permission("user:manage")
