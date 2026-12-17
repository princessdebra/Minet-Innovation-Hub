import os
import re
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import ad_auth
from ..activity import client_ip, record
from ..db import get_db
from ..models import ActivityLog, AuthSession, User
from ..security import (COOKIE_SECURE, LOCK_MINUTES, MAX_FAILED_ATTEMPTS, SESSION_COOKIE, burn_password_check,
                        create_session, get_session_user, hash_password, password_problem, permissions_for,
                        session_hours_for, verify_password)
from ..serializers import user_out

router = APIRouter(prefix="/api/auth", tags=["auth"])

# One message for every sign-in failure, so the response never reveals whether an email exists,
# is inactive or is locked.
GENERIC_FAILURE = "Incorrect email or password. After several failed attempts an account is locked for a while."
IP_FAILURE_LIMIT = int(os.getenv("IP_FAILURE_LIMIT", "20"))  # failed sign-ins from one address ...
IP_FAILURE_WINDOW_MINUTES = 15
# ad: everyone signs in with their Active Directory username. both: usernames go to AD and
# full email addresses use local passwords (demo and break-glass accounts). local: no AD.
AUTH_MODE = os.getenv("AUTH_MODE", "both").lower()
AD_EMAIL_DOMAIN = (ad_auth.AD_DOMAIN or "@ad.invalid").lower()  # directory users are stored as username@domain
DEFAULT_AD_ROLE = "Employee"  # ... inside this window block further attempts from it


def me_payload(user: User) -> dict:
    return {**user_out(user), "level": user.level, "permissions": permissions_for(user),
            "must_change_password": user.must_change_password}


class LoginIn(BaseModel):
    email: str = Field(max_length=160)
    password: str = Field(max_length=200)


def _name_from_username(username: str) -> str:
    """Minet usernames are the surname plus the first initial (SmithJ); admins can edit the name."""
    if re.fullmatch(r"[a-z]{3,}", username):
        return f"{username[:-1].capitalize()} {username[-1].upper()}"
    return " ".join(p.capitalize() for p in re.split(r"[._-]+", username) if p) or username


def _ad_login(payload, request, response, db, ip, now):
    username = payload.email.strip().lower()
    email = username + AD_EMAIL_DOMAIN
    result = ad_auth.authenticate(username, payload.password)
    if result.get("unavailable"):
        record(db, request, None, "auth.ad_unavailable", "Active Directory could not be reached", actor_email=email)
        db.commit()
        raise HTTPException(503, "The sign-in service is unavailable. Try again shortly.")
    if not result["success"]:
        record(db, request, None, "auth.login_failed", f"Failed Active Directory sign-in for {email}", actor_email=email)
        db.commit()
        raise HTTPException(401, GENERIC_FAILURE)

    user = db.scalar(select(User).where(User.ad_username == username)) \
        or db.scalar(select(User).where(User.email == email))
    if user and not user.is_active:
        record(db, request, user, "auth.login_blocked", "Sign-in blocked: account deactivated")
        db.commit()
        raise HTTPException(401, GENERIC_FAILURE)
    if not user:   # first sign-in: create the account; an administrator can change the role later
        name = _name_from_username(username)
        parts = [p for p in name.split() if p]
        user = User(name=name, initials=("".join(p[0] for p in parts[:2]) or "?").upper(), email=email,
                    role=DEFAULT_AD_ROLE, ad_username=username, password_hash=None, must_change_password=False)
        db.add(user)
        db.flush()
        record(db, request, user, "auth.ad_provisioned", "Account created from Active Directory sign-in")
    user.failed_attempts, user.locked_until, user.last_login_at = 0, None, now
    user.must_change_password = False
    if not user.ad_username:
        user.ad_username = username
    return user


@router.post("/login")
def login(payload: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    now = datetime.now()
    use_ad = AUTH_MODE == "ad" or (AUTH_MODE == "both" and "@" not in email)
    if AUTH_MODE == "ad" and "@" in email:
        raise HTTPException(401, GENERIC_FAILURE)

    # Password guessing across many accounts from one address is stopped here, before any lookup.
    ip = client_ip(request)
    if ip and (db.scalar(select(func.count()).select_from(ActivityLog).where(
            ActivityLog.action == "auth.login_failed", ActivityLog.ip == ip,
            ActivityLog.created_at >= now - timedelta(minutes=IP_FAILURE_WINDOW_MINUTES))) or 0) >= IP_FAILURE_LIMIT:
        burn_password_check(payload.password)
        raise HTTPException(429, "Too many failed attempts from this address. Try again in a few minutes.")

    if use_ad:
        user = _ad_login(payload, request, response, db, ip, now)
        token = create_session(db, user, client_ip(request))
        record(db, request, user, "auth.login", "Signed in with Active Directory")
        db.commit()
        response.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="lax", secure=COOKIE_SECURE,
                            max_age=session_hours_for(user) * 3600, path="/")
        return me_payload(user)

    user = db.scalar(select(User).where(User.email == email))

    if not user or not user.is_active or not user.password_hash:
        burn_password_check(payload.password)
        note = " (inactive account)" if user and not user.is_active else ""
        record(db, request, None, "auth.login_failed", f"Failed sign-in for {email}{note}", actor_email=email)
        db.commit()
        raise HTTPException(401, GENERIC_FAILURE)

    if user.locked_until and user.locked_until > now:
        burn_password_check(payload.password)
        record(db, request, user, "auth.login_blocked", "Sign-in blocked: account temporarily locked")
        db.commit()
        raise HTTPException(401, GENERIC_FAILURE)

    if not verify_password(payload.password, user.password_hash):
        user.failed_attempts += 1
        record(db, request, user, "auth.login_failed", "Failed sign-in: wrong password")
        if user.failed_attempts >= MAX_FAILED_ATTEMPTS:
            user.failed_attempts = 0
            user.locked_until = now + timedelta(minutes=LOCK_MINUTES)
            record(db, request, user, "auth.locked", f"Account locked for {LOCK_MINUTES} minutes after repeated failures")
        db.commit()
        raise HTTPException(401, GENERIC_FAILURE)

    user.failed_attempts, user.locked_until, user.last_login_at = 0, None, now
    token = create_session(db, user, client_ip(request))
    record(db, request, user, "auth.login", "Signed in")
    db.commit()
    response.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="lax", secure=COOKIE_SECURE,
                        max_age=session_hours_for(user) * 3600, path="/")
    return me_payload(user)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, db: Session = Depends(get_db),
           user: User = Depends(get_session_user)):
    request.state.session.revoked = True
    record(db, request, user, "auth.logout", "Signed out")
    db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")


@router.get("/me")
def me(user: User = Depends(get_session_user)):
    return me_payload(user)


class PasswordIn(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str = Field(max_length=200)


@router.post("/change-password")
def change_password(payload: PasswordIn, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(get_session_user)):
    if not user.password_hash:
        raise HTTPException(422, {"errors": {"current_password": "Your password is managed by Active Directory. Change it through your Windows account."}})
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(422, {"errors": {"current_password": "Your current password is not correct."}})
    problem = password_problem(payload.new_password, user)
    if problem:
        raise HTTPException(422, {"errors": {"new_password": problem}})
    if payload.new_password == payload.current_password:
        raise HTTPException(422, {"errors": {"new_password": "Choose a password you have not used for this account."}})
    user.password_hash = hash_password(payload.new_password)
    user.must_change_password = False
    for s in db.scalars(select(AuthSession).where(AuthSession.user_id == user.id, AuthSession.revoked.is_(False))):
        if s.id != request.state.session.id:
            s.revoked = True
    record(db, request, user, "auth.password_changed", "Changed their password")
    db.commit()
    return me_payload(user)
