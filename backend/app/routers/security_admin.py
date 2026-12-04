"""IT admin: the security log and account support.

An IT admin sees sign-ins, failed attempts, lockouts and password changes, and can unlock an
account, issue a temporary password or force a sign-out. They cannot read ideas or Academy
content, cannot change anyone's role, and cannot touch Super admin or IT admin accounts, so
this role can never be used to take over a stronger account.
"""
import csv
import io
from datetime import date, datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..activity import record
from ..db import get_db
from ..models import ActivityLog, AuthSession, User
from ..security import (IT_ADMIN_MANAGES, IT_ADMIN_MAY_UNLOCK, SUPER_ADMIN_ROLE, generate_temp_password,
                        hash_password, require_permission, revoke_sessions)

router = APIRouter(prefix="/api/admin/security", tags=["security"])

# What counts as "security" activity. Nothing about ideas or learning is ever returned here.
SECURITY_ACTIONS = (
    "auth.login", "auth.login_failed", "auth.login_blocked", "auth.locked", "auth.logout",
    "auth.password_changed", "admin.password_reset", "admin.account_unlocked",
    "admin.session_revoked", "admin.user_created", "admin.user_deactivated", "admin.user_activated",
    "admin.role_changed",
)
KINDS = {
    "failed": ("auth.login_failed", "auth.login_blocked"),
    "lockout": ("auth.locked", "admin.account_unlocked"),
    "password": ("auth.password_changed", "admin.password_reset"),
    "signin": ("auth.login", "auth.logout"),
    "accounts": ("admin.user_created", "admin.user_deactivated", "admin.user_activated", "admin.role_changed",
                 "admin.session_revoked"),
}


def _iso(d: Optional[datetime]) -> Optional[str]:
    return d.isoformat() if d else None


def _event(a: ActivityLog) -> dict:
    return {"id": a.id, "time": _iso(a.created_at), "action": a.action, "summary": a.summary,
            "user": a.user.name if a.user else None, "email": a.actor_email, "ip": a.ip}


def _events_query(kind, q, date_from, date_to):
    actions = KINDS.get(kind or "", SECURITY_ACTIONS)
    stmt = select(ActivityLog).where(ActivityLog.action.in_(actions)).order_by(ActivityLog.id.desc())
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(ActivityLog.summary.ilike(like), ActivityLog.actor_email.ilike(like),
                              ActivityLog.ip.ilike(like)))
    if date_from:
        stmt = stmt.where(ActivityLog.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        stmt = stmt.where(ActivityLog.created_at < datetime.combine(date_to + timedelta(days=1), datetime.min.time()))
    return stmt


@router.get("/overview", dependencies=[Depends(require_permission("security:view"))])
def overview(db: Session = Depends(get_db)):
    now = datetime.now()
    since24, since7 = now - timedelta(hours=24), now - timedelta(days=7)

    def count(actions, since):
        return db.scalar(select(func.count()).select_from(ActivityLog)
                         .where(ActivityLog.action.in_(actions), ActivityLog.created_at >= since)) or 0

    locked = list(db.scalars(select(User).where(User.locked_until > now).order_by(User.locked_until)))
    # Repeated failures from one address in a day: a hint of password guessing.
    noisy = db.execute(
        select(ActivityLog.ip, func.count().label("n")).where(
            ActivityLog.action == "auth.login_failed", ActivityLog.created_at >= since24,
            ActivityLog.ip.is_not(None)).group_by(ActivityLog.ip).having(func.count() >= 5)
        .order_by(func.count().desc()).limit(5)).all()
    active_sessions = db.scalar(select(func.count()).select_from(AuthSession).where(
        AuthSession.revoked.is_(False), AuthSession.expires_at > now)) or 0
    return {
        "failed_24h": count(KINDS["failed"], since24),
        "failed_7d": count(KINDS["failed"], since7),
        "signins_24h": count(("auth.login",), since24),
        "password_changes_7d": count(KINDS["password"], since7),
        "locked_now": [{"id": u.id, "name": u.name, "email": u.email, "role": u.role,
                        "locked_until": _iso(u.locked_until)} for u in locked],
        "active_sessions": active_sessions,
        "must_change_password": db.scalar(select(func.count()).select_from(User)
                                          .where(User.must_change_password.is_(True), User.is_active.is_(True))) or 0,
        "noisy_addresses": [{"ip": ip, "failures": n} for ip, n in noisy],
        "recent": [_event(a) for a in db.scalars(_events_query(None, None, None, None).limit(10)).unique()],
    }


@router.get("/events", dependencies=[Depends(require_permission("security:view"))])
def events(kind: Optional[str] = None, q: Optional[str] = None, date_from: Optional[date] = None,
           date_to: Optional[date] = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
           db: Session = Depends(get_db)):
    stmt = _events_query(kind, q, date_from, date_to)
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = db.scalars(stmt.limit(limit).offset(offset)).unique().all()
    return {"items": [_event(a) for a in rows], "total": total, "limit": limit, "offset": offset,
            "kinds": list(KINDS)}


@router.get("/events/export.csv")
def export_events(request: Request, kind: Optional[str] = None, q: Optional[str] = None,
                  date_from: Optional[date] = None, date_to: Optional[date] = None,
                  db: Session = Depends(get_db), actor: User = Depends(require_permission("security:export"))):
    rows = db.scalars(_events_query(kind, q, date_from, date_to).limit(5000)).unique().all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["time", "user", "email", "action", "summary", "ip"])
    for a in rows:
        # A leading = + - @ in a cell can run as a formula in Excel, so neutralise it.
        cells = [_iso(a.created_at), a.user.name if a.user else "", a.actor_email or "", a.action, a.summary,
                 a.ip or ""]
        w.writerow([("'" + c) if isinstance(c, str) and c[:1] in ("=", "+", "-", "@") else c for c in cells])
    record(db, request, actor, "admin.security_exported", f"Exported {len(rows)} security log rows to CSV")
    db.commit()
    name = f"security-log-{datetime.now():%Y%m%d-%H%M}.csv"
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/accounts", dependencies=[Depends(require_permission("security:view"))])
def accounts(search: Optional[str] = None, state: Optional[str] = None, db: Session = Depends(get_db)):
    """Sign-in state of every account. No ideas, courses or progress: only what support needs."""
    now = datetime.now()
    stmt = select(User).order_by(User.name)
    if search and search.strip():
        like = f"%{search.strip()}%"
        stmt = stmt.where(or_(User.name.ilike(like), User.email.ilike(like)))
    if state == "locked":
        stmt = stmt.where(User.locked_until > now)
    elif state == "inactive":
        stmt = stmt.where(User.is_active.is_(False))
    elif state == "must_change":
        stmt = stmt.where(User.must_change_password.is_(True))
    sessions = dict(db.execute(select(AuthSession.user_id, func.count()).where(
        AuthSession.revoked.is_(False), AuthSession.expires_at > now).group_by(AuthSession.user_id)).all())
    return {"items": [{
        "id": u.id, "name": u.name, "email": u.email, "role": u.role, "is_active": u.is_active,
        "locked": bool(u.locked_until and u.locked_until > now), "locked_until": _iso(u.locked_until),
        "failed_attempts": u.failed_attempts, "must_change_password": u.must_change_password,
        "last_login_at": _iso(u.last_login_at), "active_sessions": sessions.get(u.id, 0),
        "can_unlock": u.role in IT_ADMIN_MAY_UNLOCK, "can_reset": u.role in IT_ADMIN_MANAGES,
    } for u in db.scalars(stmt)]}


def _target(db: Session, actor: User, user_id: int, allowed: tuple) -> User:
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(404, "User not found")
    if target.id == actor.id:
        raise HTTPException(409, "Use Change password on your own account.")
    if actor.role != SUPER_ADMIN_ROLE and target.role not in allowed:
        raise HTTPException(403, "An IT admin cannot do this for this type of account. Ask a Super admin.")
    return target


@router.post("/accounts/{user_id}/unlock")
def unlock(user_id: int, request: Request, db: Session = Depends(get_db),
           actor: User = Depends(require_permission("security:unlock"))):
    u = _target(db, actor, user_id, IT_ADMIN_MAY_UNLOCK)
    u.failed_attempts, u.locked_until = 0, None
    record(db, request, actor, "admin.account_unlocked", f"Unlocked {u.name} ({u.email})", "user", u.id)
    db.commit()
    return {"ok": True}


@router.post("/accounts/{user_id}/reset-password")
def reset_password(user_id: int, request: Request, db: Session = Depends(get_db),
                   actor: User = Depends(require_permission("security:reset_password"))):
    u = _target(db, actor, user_id, IT_ADMIN_MANAGES)
    temp = generate_temp_password()
    u.password_hash, u.must_change_password = hash_password(temp), True
    u.failed_attempts, u.locked_until = 0, None
    revoke_sessions(db, u.id)
    record(db, request, actor, "admin.password_reset", f"Reset password for {u.name} ({u.email})", "user", u.id)
    db.commit()
    return {"temporary_password": temp, "email": u.email}


@router.post("/accounts/{user_id}/sign-out")
def sign_out(user_id: int, request: Request, db: Session = Depends(get_db),
             actor: User = Depends(require_permission("security:reset_password"))):
    u = _target(db, actor, user_id, IT_ADMIN_MANAGES)
    revoke_sessions(db, u.id)
    record(db, request, actor, "admin.session_revoked", f"Signed {u.name} ({u.email}) out of every device", "user", u.id)
    db.commit()
    return {"ok": True}
