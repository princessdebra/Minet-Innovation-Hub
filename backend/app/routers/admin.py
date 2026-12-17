import csv
import io
import re
from datetime import date, datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from .. import idea_review
from ..activity import record
from ..constants import IDEA_PIPELINE
from ..db import get_db
from ..lms_models import Certificate, Course, Enrollment
from ..models import (ActivityLog, Experiment, Idea, LearningPath, MentorRequest, User, UserPathProgress)
from ..security import (ADMIN_ROLE, DEFAULT_ROLE, IT_ADMIN_ROLE, ROLE_INFO, ROLES, SUPER_ADMIN_ROLE,
                        generate_temp_password, hash_password, require_permission, revoke_sessions)
from ..serializers import experiment_card, idea_card, idea_detail, idea_horizon, type_names
from ..services import path_state, progress_map

router = APIRouter(prefix="/api/admin", tags=["admin"])

# Every route names the permission it needs. There is no blanket "admin" gate: what each role may
# open is decided here, on the server.
needs_users = Depends(require_permission("user:manage"))
needs_ideas = Depends(require_permission("idea:view_all"))
needs_activity = Depends(require_permission("activity:view_all"))

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
CATEGORIES = ["auth", "idea", "learning", "academy", "community", "mentor", "admin", "navigation"]
USER_ACTIONS = ("idea", "learning", "academy", "community", "mentor")


def iso(d: Optional[datetime]) -> Optional[str]:
    return d.isoformat() if d else None


def initials_for(name: str) -> str:
    parts = [p for p in re.split(r"\s+", name.strip()) if p]
    return ("".join(p[0] for p in parts[:2]) or "?").upper()


def user_row(u: User, ideas: dict, done: dict, last_act: dict) -> dict:
    return {"id": u.id, "name": u.name, "initials": u.initials, "email": u.email, "role": u.role,
            "level": u.level, "ad_username": u.ad_username, "is_active": u.is_active, "must_change_password": u.must_change_password,
            "locked": bool(u.locked_until and u.locked_until > datetime.now()),
            "created_at": iso(u.created_at), "last_login_at": iso(u.last_login_at),
            "last_activity_at": iso(last_act.get(u.id)),
            "ideas_submitted": ideas.get(u.id, 0), "paths_completed": done.get(u.id, 0)}


def _aggregates(db: Session):
    ideas = dict(db.execute(select(Idea.owner_id, func.count())
                            .where(Idea.status != "Draft", Idea.is_duplicate.is_(False))
                            .group_by(Idea.owner_id)).all())
    done = dict(db.execute(select(UserPathProgress.user_id, func.count())
                           .where(UserPathProgress.completed_at.is_not(None))
                           .group_by(UserPathProgress.user_id)).all())
    last_act = dict(db.execute(select(ActivityLog.user_id, func.max(ActivityLog.created_at))
                               .where(ActivityLog.user_id.is_not(None), ActivityLog.action != "navigation.page_view")
                               .group_by(ActivityLog.user_id)).all())
    return ideas, done, last_act


def activity_out(a: ActivityLog) -> dict:
    u = a.user
    return {"id": a.id, "created_at": iso(a.created_at), "action": a.action, "category": a.category,
            "summary": a.summary, "entity_type": a.entity_type, "entity_id": a.entity_id, "ip": a.ip,
            "actor_email": a.actor_email,
            "user": {"id": u.id, "name": u.name, "initials": u.initials, "email": u.email} if u else None}


def activity_query(user_id, category, action, q, date_from, date_to, include_views):
    stmt = select(ActivityLog).options(joinedload(ActivityLog.user)).order_by(ActivityLog.id.desc())
    if user_id:
        stmt = stmt.where(ActivityLog.user_id == user_id)
    if category:
        stmt = stmt.where(ActivityLog.category == category)
    if action:
        stmt = stmt.where(ActivityLog.action == action)
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(ActivityLog.summary.ilike(like), ActivityLog.actor_email.ilike(like)))
    if date_from:
        stmt = stmt.where(ActivityLog.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        stmt = stmt.where(ActivityLog.created_at < datetime.combine(date_to + timedelta(days=1), datetime.min.time()))
    if not include_views and category != "navigation":
        stmt = stmt.where(ActivityLog.action != "navigation.page_view")
    return stmt


# ---------- overview ----------
@router.get("/overview", dependencies=[needs_ideas])
def overview(db: Session = Depends(get_db)):
    now = datetime.now()
    users = list(db.scalars(select(User)))
    regular = [u for u in users if u.role not in (SUPER_ADMIN_ROLE, IT_ADMIN_ROLE)]
    active = [u for u in regular if u.is_active]
    since7, since1 = now - timedelta(days=7), now - timedelta(days=1)

    signed_in_7d = db.scalar(select(func.count(func.distinct(ActivityLog.user_id)))
                             .where(ActivityLog.action == "auth.login", ActivityLog.created_at >= since7)) or 0
    logins_24h = db.scalar(select(func.count()).select_from(ActivityLog)
                           .where(ActivityLog.action == "auth.login", ActivityLog.created_at >= since1)) or 0
    failed_24h = db.scalar(select(func.count()).select_from(ActivityLog)
                           .where(ActivityLog.action.in_(["auth.login_failed", "auth.login_blocked"]),
                                  ActivityLog.created_at >= since1)) or 0
    status_counts = dict(db.execute(select(Idea.status, func.count())
                                    .where(Idea.is_duplicate.is_(False)).group_by(Idea.status)).all())
    inactive_cutoff = now - timedelta(days=14)
    inactive = [u for u in active if not u.last_login_at or u.last_login_at < inactive_cutoff]

    # 14-day series (logins and user actions per day)
    start = (now - timedelta(days=13)).replace(hour=0, minute=0, second=0, microsecond=0)
    rows = db.execute(select(func.date(ActivityLog.created_at), ActivityLog.category, ActivityLog.action, func.count())
                      .where(ActivityLog.created_at >= start, ActivityLog.action != "navigation.page_view")
                      .group_by(func.date(ActivityLog.created_at), ActivityLog.category, ActivityLog.action)).all()
    series = {(start + timedelta(days=i)).date().isoformat(): {"logins": 0, "actions": 0} for i in range(14)}
    for d, cat, act, n in rows:
        key = d.isoformat() if isinstance(d, date) else str(d)
        if key not in series:
            continue
        if act == "auth.login":
            series[key]["logins"] += n
        elif cat in USER_ACTIONS:
            series[key]["actions"] += n

    top = db.execute(select(ActivityLog.user_id, func.count().label("n"))
                     .where(ActivityLog.user_id.is_not(None), ActivityLog.category.in_(USER_ACTIONS),
                            ActivityLog.created_at >= now - timedelta(days=30))
                     .group_by(ActivityLog.user_id).order_by(func.count().desc()).limit(5)).all()
    by_id = {u.id: u for u in users}
    recent = db.scalars(select(ActivityLog).options(joinedload(ActivityLog.user))
                        .where(ActivityLog.action != "navigation.page_view")
                        .order_by(ActivityLog.id.desc()).limit(10)).unique().all()
    return {
        "stats": {
            "users_total": len(regular), "users_active": len(active),
            "admins": sum(1 for u in users if u.role in (SUPER_ADMIN_ROLE, IT_ADMIN_ROLE)),
            "signed_in_7d": signed_in_7d, "never_signed_in": sum(1 for u in active if not u.last_login_at),
            "logins_24h": logins_24h, "failed_logins_24h": failed_24h,
            "ideas_submitted": sum(n for s, n in status_counts.items() if s != "Draft"),
            "drafts": status_counts.get("Draft", 0),
            "experiments": db.scalar(select(func.count()).select_from(Experiment)) or 0,
            "paths_completed": db.scalar(select(func.count()).select_from(UserPathProgress)
                                         .where(UserPathProgress.completed_at.is_not(None))) or 0,
            "mentor_requests": db.scalar(select(func.count()).select_from(MentorRequest)) or 0,
            "courses_published": db.scalar(select(func.count()).select_from(Course)
                                           .where(Course.status == "published")) or 0,
            "enrolments": db.scalar(select(func.count()).select_from(Enrollment)) or 0,
            "certificates_issued": db.scalar(select(func.count()).select_from(Certificate)
                                             .where(Certificate.revoked_at.is_(None))) or 0,
        },
        "ideas_by_status": [{"status": s, "count": n} for s, n in sorted(status_counts.items()) if s != "Draft"],
        "series": [{"date": d, **v} for d, v in series.items()],
        "top_users": [{"id": uid, "name": by_id[uid].name, "initials": by_id[uid].initials, "count": n}
                      for uid, n in top if uid in by_id],
        "inactive_users": [{"id": u.id, "name": u.name, "last_login_at": iso(u.last_login_at)} for u in inactive[:6]],
        "inactive_count": len(inactive),
        "recent": [activity_out(a) for a in recent],
    }


# ---------- users ----------
@router.get("/users", dependencies=[needs_users])
def list_users(search: Optional[str] = None, role: Optional[str] = None, status: Optional[str] = None,
               db: Session = Depends(get_db)):
    stmt = select(User).order_by(User.name)
    if role in ROLES:
        stmt = stmt.where(User.role == role)
    if status == "active":
        stmt = stmt.where(User.is_active.is_(True))
    elif status == "inactive":
        stmt = stmt.where(User.is_active.is_(False))
    if search and search.strip():
        like = f"%{search.strip()}%"
        stmt = stmt.where(or_(User.name.ilike(like), User.email.ilike(like)))
    ideas, done, last_act = _aggregates(db)
    return {"items": [user_row(u, ideas, done, last_act) for u in db.scalars(stmt)], "roles": ROLE_INFO}


class UserCreate(BaseModel):
    name: str = Field("", max_length=120)
    email: str = Field("", max_length=160)
    role: str = DEFAULT_ROLE


@router.post("/users", status_code=201)
def create_user(payload: UserCreate, request: Request, db: Session = Depends(get_db), admin: User = Depends(require_permission("user:manage"))):
    name, email = payload.name.strip(), payload.email.strip().lower()
    errors = {}
    if len(name) < 2:
        errors["name"] = "Enter the person's full name."
    if not EMAIL_RE.match(email):
        errors["email"] = "Enter a valid email address."
    elif db.scalar(select(User.id).where(User.email == email)):
        errors["email"] = "A user with this email already exists."
    if payload.role not in ROLES:
        errors["role"] = "Choose a role from the list."
    if errors:
        raise HTTPException(422, {"errors": errors})
    temp = generate_temp_password()
    u = User(name=name, initials=initials_for(name), email=email, role=payload.role,
             password_hash=hash_password(temp), must_change_password=True, created_by_id=admin.id)
    db.add(u)
    db.flush()
    record(db, request, admin, "admin.user_created", f"Created {payload.role} account for {name} ({email})", "user", u.id)
    db.commit()
    ideas, done, last_act = _aggregates(db)
    return {"user": user_row(u, ideas, done, last_act), "temporary_password": temp}


class UserUpdate(BaseModel):
    name: Optional[str] = Field(None, max_length=120)
    role: Optional[str] = None
    is_active: Optional[bool] = None
    ad_username: Optional[str] = Field(None, max_length=80)


def _other_active_admins(db: Session, exclude_id: int) -> int:
    return db.scalar(select(func.count()).select_from(User)
                     .where(User.role == ADMIN_ROLE, User.is_active.is_(True), User.id != exclude_id)) or 0


@router.put("/users/{user_id}")
def update_user(user_id: int, payload: UserUpdate, request: Request, db: Session = Depends(get_db),
                admin: User = Depends(require_permission("user:manage"))):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found")
    changes = []
    if payload.name is not None and payload.name.strip() and payload.name.strip() != u.name:
        u.name, u.initials = payload.name.strip(), initials_for(payload.name)
        changes.append("name")
    if payload.role is not None and payload.role != u.role:
        if payload.role not in ROLES:
            raise HTTPException(422, {"errors": {"role": "Choose a role from the list."}})
        if u.id == admin.id:
            raise HTTPException(409, "You cannot change your own role.")
        if u.role == ADMIN_ROLE and u.is_active and _other_active_admins(db, u.id) == 0:
            raise HTTPException(409, "There must be at least one active Super admin.")
        changes.append(f"role {u.role} to {payload.role}")
        record(db, request, admin, "admin.role_changed",
               f"Changed role of {u.name} ({u.email}) from {u.role} to {payload.role}", "user", u.id)
        u.role = payload.role
        revoke_sessions(db, u.id)   # the new role takes effect at the next sign-in
    if payload.ad_username is not None:
        new = payload.ad_username.strip().lower() or None
        if new and not re.fullmatch(r"[a-z0-9._-]{2,80}", new):
            raise HTTPException(422, {"errors": {"ad_username": "Use the username only, without @domain."}})
        if new != u.ad_username:
            if new and db.scalar(select(User.id).where(User.ad_username == new, User.id != u.id)):
                raise HTTPException(422, {"errors": {"ad_username": "Another account already uses this username."}})
            changes.append(f"Active Directory username {u.ad_username or 'none'} to {new or 'none'}")
            u.ad_username = new
    if payload.is_active is not None and payload.is_active != u.is_active:
        if u.id == admin.id:
            raise HTTPException(409, "You cannot deactivate your own account.")
        if not payload.is_active and u.role == ADMIN_ROLE and _other_active_admins(db, u.id) == 0:
            raise HTTPException(409, "There must be at least one active Super admin.")
        u.is_active = payload.is_active
        if not payload.is_active:
            revoke_sessions(db, u.id)
        changes.append("activated" if payload.is_active else "deactivated")
    if changes:
        action = "admin.user_deactivated" if "deactivated" in changes else \
                 "admin.user_activated" if "activated" in changes else "admin.user_updated"
        record(db, request, admin, action, f"Updated {u.name} ({u.email}): {', '.join(changes)}", "user", u.id)
        db.commit()
    ideas, done, last_act = _aggregates(db)
    return user_row(u, ideas, done, last_act)


@router.post("/users/{user_id}/reset-password")
def reset_password(user_id: int, request: Request, db: Session = Depends(get_db),
                   admin: User = Depends(require_permission("user:manage"))):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found")
    temp = generate_temp_password()
    u.password_hash, u.must_change_password = hash_password(temp), True
    u.failed_attempts, u.locked_until = 0, None
    revoke_sessions(db, u.id)
    record(db, request, admin, "admin.password_reset", f"Reset password for {u.name} ({u.email})", "user", u.id)
    db.commit()
    return {"temporary_password": temp, "email": u.email}


@router.get("/users/{user_id}", dependencies=[needs_users])
def user_detail(user_id: int, db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found")
    ideas, done, last_act = _aggregates(db)
    ideas_list = db.scalars(select(Idea).where(Idea.owner_id == u.id, Idea.is_duplicate.is_(False)).order_by(Idea.id.desc()))
    exps = db.scalars(select(Experiment).where(Experiment.owner_id == u.id).order_by(Experiment.id))
    progress = progress_map(db, u)
    learning = []
    for p in db.scalars(select(LearningPath).order_by(LearningPath.sort_order)):
        s = path_state(p, progress.get(p.id))
        if s["status"] != "not_started":
            learning.append({"id": p.id, "title": p.title, "percent": s["percent"], "status": s["status"]})
    recent = db.scalars(select(ActivityLog).options(joinedload(ActivityLog.user))
                        .where(ActivityLog.user_id == u.id, ActivityLog.action != "navigation.page_view")
                        .order_by(ActivityLog.id.desc()).limit(15)).unique().all()
    mentor = db.scalar(select(func.count()).select_from(MentorRequest).where(MentorRequest.user_id == u.id)) or 0
    courses = [{"id": c.id, "title": c.title, "status": e.status, "percent": e.progress_percent,
                "completed_at": iso(e.completed_at)}
               for e, c in db.execute(select(Enrollment, Course).join(Course, Course.id == Enrollment.course_id)
                                      .where(Enrollment.user_id == u.id).order_by(Enrollment.id.desc()))]
    certificates = db.scalar(select(func.count()).select_from(Certificate)
                             .where(Certificate.user_id == u.id, Certificate.revoked_at.is_(None))) or 0
    return {
        "user": user_row(u, ideas, done, last_act),
        "ideas": [{**idea_card(i), "created_at": iso(i.created_at)} for i in ideas_list],
        "experiments": [experiment_card(e) for e in exps],
        "learning": learning, "courses": courses, "certificates": certificates, "mentor_requests": mentor,
        "activity": [activity_out(a) for a in recent],
    }


# ---------- activity ----------
@router.get("/activity", dependencies=[needs_activity])
def activity(user_id: Optional[int] = None, category: Optional[str] = None, action: Optional[str] = None,
             q: Optional[str] = None, date_from: Optional[date] = None, date_to: Optional[date] = None,
             include_views: bool = False, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
             db: Session = Depends(get_db)):
    stmt = activity_query(user_id, category, action, q, date_from, date_to, include_views)
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = db.scalars(stmt.limit(limit).offset(offset)).unique().all()
    actions = [a for (a,) in db.execute(select(ActivityLog.action).distinct().order_by(ActivityLog.action)).all()]
    return {"items": [activity_out(a) for a in rows], "total": total, "limit": limit, "offset": offset,
            "categories": CATEGORIES, "actions": actions}


@router.get("/activity/export.csv")
def export_activity(request: Request, user_id: Optional[int] = None, category: Optional[str] = None,
                    action: Optional[str] = None, q: Optional[str] = None, date_from: Optional[date] = None,
                    date_to: Optional[date] = None, include_views: bool = False, db: Session = Depends(get_db),
                    admin: User = Depends(require_permission("activity:view_all"))):
    rows = db.scalars(activity_query(user_id, category, action, q, date_from, date_to, include_views)
                      .limit(5000)).unique().all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["time", "user", "email", "action", "summary", "ip"])
    for a in rows:
        w.writerow([iso(a.created_at), a.user.name if a.user else "", a.actor_email or "", a.action, a.summary, a.ip or ""])
    record(db, request, admin, "admin.activity_exported", f"Exported {len(rows)} activity rows to CSV")
    db.commit()
    name = f"activity-{datetime.now():%Y%m%d-%H%M}.csv"
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ---------- ideas across all users ----------
@router.get("/ideas", dependencies=[needs_ideas])
def all_ideas(status: Optional[str] = None, owner_id: Optional[int] = None, q: Optional[str] = None,
              db: Session = Depends(get_db)):
    stmt = select(Idea).where(Idea.is_duplicate.is_(False)).order_by(Idea.id.desc())
    if status:
        stmt = stmt.where(Idea.status == status)
    else:
        stmt = stmt.where(Idea.status != "Archived")     # archived ideas show only when asked for
    if owner_id:
        stmt = stmt.where(Idea.owner_id == owner_id)
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Idea.title.ilike(like), Idea.reference_id.ilike(like)))
    items = db.scalars(stmt).all()
    return {"items": [{
        "id": i.id, "reference_id": i.reference_id, "title": i.title, "status": i.status, "stage": i.stage.name,
        "owner": {"id": i.owner.id, "name": i.owner.name}, "horizon": idea_horizon(i),
        "types": type_names(i.types), "challenge": i.challenge.title if i.challenge else None,
        "created_at": iso(i.created_at), "submitted_at": iso(i.submitted_at)} for i in items],
        "statuses": ["Draft", "Submitted", "In review", "Needs clarification", "Completed", "Archived"],
        "stages": IDEA_PIPELINE}


@router.get("/ideas/{idea_id}", dependencies=[needs_ideas])
def idea_view(idea_id: int, db: Session = Depends(get_db)):
    i = db.get(Idea, idea_id)
    if not i:
        raise HTTPException(404, "Idea not found")
    return _idea_admin_view(db, i)


def _idea_admin_view(db: Session, i: Idea) -> dict:
    return {**idea_detail(i), "owner_email": i.owner.email, "created_at": iso(i.created_at),
            "submitted_at": iso(i.submitted_at), "pipeline": IDEA_PIPELINE,
            "history": idea_review.history(db, i), "feedback": idea_review.latest_feedback(db, i)}


class ReviewNote(BaseModel):
    note: str = Field("", max_length=1000)


def _review(db: Session, idea_id: int, request: Request, user, action: str, note: str, label: str) -> dict:
    i = db.get(Idea, idea_id)
    if not i or i.is_duplicate:
        raise HTTPException(404, "Idea not found")
    getattr(idea_review, action)(db, i, user, note)
    record(db, request, user, f"idea.{label}", f'{label.capitalize()} idea "{i.title}" ({i.reference_id}) at {i.stage.name}',
           "idea", i.id)
    db.commit()
    return _idea_admin_view(db, i)


@router.post("/ideas/{idea_id}/advance")
def advance_idea(idea_id: int, payload: ReviewNote, request: Request, db: Session = Depends(get_db),
                 user=Depends(require_permission("idea:review"))):
    return _review(db, idea_id, request, user, "advance", payload.note, "advanced")


@router.post("/ideas/{idea_id}/return")
def return_idea(idea_id: int, payload: ReviewNote, request: Request, db: Session = Depends(get_db),
                user=Depends(require_permission("idea:review"))):
    return _review(db, idea_id, request, user, "return_to_owner", payload.note, "returned")


@router.post("/ideas/{idea_id}/archive")
def archive_idea(idea_id: int, payload: ReviewNote, request: Request, db: Session = Depends(get_db),
                 user=Depends(require_permission("idea:review"))):
    return _review(db, idea_id, request, user, "archive", payload.note, "archived")


@router.post("/ideas/{idea_id}/restore")
def restore_idea(idea_id: int, payload: ReviewNote, request: Request, db: Session = Depends(get_db),
                 user=Depends(require_permission("idea:review"))):
    return _review(db, idea_id, request, user, "restore", payload.note, "restored")


@router.post("/ideas/{idea_id}/complete")
def complete_idea(idea_id: int, payload: ReviewNote, request: Request, db: Session = Depends(get_db),
                  user=Depends(require_permission("idea:review"))):
    return _review(db, idea_id, request, user, "complete", payload.note, "completed")
