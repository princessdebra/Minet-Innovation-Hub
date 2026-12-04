"""Academy levels: Explorer, Associate, Practitioner, Champion.

An Innovation admin moves a person up one level at a time, with a reason, and every change is
kept in a history. Only a Super admin can jump levels or move someone down. Course completions
are shown as evidence for the decision but never promote anyone automatically.
"""
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..activity import record
from ..db import get_db
from ..engagement_models import Notification
from ..lms_models import Certificate, Enrollment
from ..models import Idea, LevelChange, User
from ..security import (DEFAULT_ROLE, INNOVATION_ADMIN_ROLE, LEVELS, get_current_user, has_permission,
                        require_permission)

router = APIRouter(prefix="/api", tags=["levels"])


def _next(level: str) -> Optional[str]:
    i = LEVELS.index(level) if level in LEVELS else 0
    return LEVELS[i + 1] if i + 1 < len(LEVELS) else None


def _iso(d: Optional[datetime]) -> Optional[str]:
    return d.isoformat() if d else None


def _history(db: Session, user_id: int) -> list[dict]:
    rows = db.scalars(select(LevelChange).where(LevelChange.user_id == user_id)
                      .order_by(LevelChange.id.desc())).all()
    return [{"from": r.from_level, "to": r.to_level, "reason": r.reason, "time": _iso(r.created_at),
             "by": r.changed_by.name if r.changed_by else None} for r in rows]


@router.get("/levels/me")
def my_level(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return {"level": user.level, "next_level": _next(user.level), "levels": list(LEVELS),
            "history": _history(db, user.id)}


@router.get("/admin/levels", dependencies=[Depends(require_permission("level:manage"))])
def people(search: Optional[str] = None, level: Optional[str] = None, db: Session = Depends(get_db)):
    stmt = select(User).where(User.is_active.is_(True),
                              User.role.in_((DEFAULT_ROLE, INNOVATION_ADMIN_ROLE))).order_by(User.name)
    if level in LEVELS:
        stmt = stmt.where(User.level == level)
    if search and search.strip():
        like = f"%{search.strip()}%"
        stmt = stmt.where(User.name.ilike(like) | User.email.ilike(like))
    users = list(db.scalars(stmt))
    ids = [u.id for u in users] or [0]
    done = dict(db.execute(select(Enrollment.user_id, func.count()).where(
        Enrollment.user_id.in_(ids), Enrollment.status == "completed").group_by(Enrollment.user_id)).all())
    certs = dict(db.execute(select(Certificate.user_id, func.count()).where(
        Certificate.user_id.in_(ids)).group_by(Certificate.user_id)).all())
    ideas = dict(db.execute(select(Idea.owner_id, func.count()).where(
        Idea.owner_id.in_(ids), Idea.status != "Draft").group_by(Idea.owner_id)).all())
    last = dict(db.execute(select(LevelChange.user_id, func.max(LevelChange.created_at)).where(
        LevelChange.user_id.in_(ids)).group_by(LevelChange.user_id)).all())
    return {"levels": list(LEVELS), "items": [{
        "id": u.id, "name": u.name, "email": u.email, "role": u.role, "level": u.level,
        "next_level": _next(u.level), "courses_completed": done.get(u.id, 0),
        "certificates": certs.get(u.id, 0), "ideas_submitted": ideas.get(u.id, 0),
        "last_changed": _iso(last.get(u.id)),
    } for u in users]}


@router.get("/admin/levels/{user_id}/history", dependencies=[Depends(require_permission("level:manage"))])
def person_history(user_id: int, db: Session = Depends(get_db)):
    if not db.get(User, user_id):
        raise HTTPException(404, "User not found")
    return {"history": _history(db, user_id)}


class LevelIn(BaseModel):
    level: str
    reason: str = Field("", max_length=400)


@router.post("/admin/levels/{user_id}")
def set_level(user_id: int, payload: LevelIn, request: Request, db: Session = Depends(get_db),
              actor: User = Depends(require_permission("level:manage"))):
    target = db.get(User, user_id)
    if not target or not target.is_active:
        raise HTTPException(404, "User not found")
    if payload.level not in LEVELS:
        raise HTTPException(422, {"errors": {"level": "Choose one of: " + ", ".join(LEVELS) + "."}})
    reason = payload.reason.strip()
    if len(reason) < 10:
        raise HTTPException(422, {"errors": {"reason": "Give a reason of at least 10 characters. It is kept in the history."}})
    if target.id == actor.id:
        raise HTTPException(409, "You cannot change your own level.")
    if target.role not in (DEFAULT_ROLE, INNOVATION_ADMIN_ROLE):
        raise HTTPException(422, {"errors": {"level": "Levels apply to employees and Innovation admins."}})
    if payload.level == target.level:
        raise HTTPException(409, f"{target.name} is already {target.level}.")
    if not has_permission(actor, "level:set_any") and payload.level != _next(target.level):
        raise HTTPException(403, "An Innovation admin can promote someone one level at a time. "
                                 "Moving down or skipping a level needs a Super admin.")
    old = target.level
    target.level = payload.level
    db.add(LevelChange(user_id=target.id, from_level=old, to_level=payload.level, reason=reason,
                       changed_by_id=actor.id))
    up = LEVELS.index(payload.level) > LEVELS.index(old)
    record(db, request, actor, "admin.level_changed",
           f"{'Promoted' if up else 'Moved'} {target.name} from {old} to {payload.level}", "user", target.id)
    if up:
        db.add(Notification(
            user_id=target.id, rule="level.promoted", category="milestone",
            dedupe_key=f"level:{target.id}:{payload.level}:{int(datetime.now().timestamp())}",
            title=f"You are now {payload.level}",
            body=f"You have moved up from {old} to {payload.level}. Reason: {reason}",
            link="/learn/courses", action_label="See courses", priority=60, variant="A",
            in_app=True, created_at=datetime.now()))
    db.commit()
    return {"id": target.id, "level": target.level, "next_level": _next(target.level)}
