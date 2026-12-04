"""Challenges on the Explore page.

Everyone signed in sees Approved challenges. An Innovation admin can propose a challenge; it
stays Pending, visible only to its author and to Super admins, until a Super admin approves it.
A Super admin's own challenges are approved straight away. Approving, rejecting and every edit
is written to the activity log.
"""
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..activity import record
from ..constants import SOURCES
from ..db import get_db
from ..models import Challenge, Horizon, Idea, InnovationType, User
from ..security import get_current_user, has_permission, require_permission
from ..serializers import challenge_card, idea_card

router = APIRouter(prefix="/api", tags=["challenges"])

APPROVED, PENDING, REJECTED = "Approved", "Pending", "Rejected"


def _iso(d: Optional[datetime]) -> Optional[str]:
    return d.isoformat() if d else None


def _names_for(db: Session, challenges) -> dict:
    ids = {i for c in challenges for i in (c.created_by_id, c.reviewed_by_id) if i}
    return dict(db.execute(select(User.id, User.name).where(User.id.in_(ids))).all()) if ids else {}


def _admin_card(c: Challenge, names: dict) -> dict:
    return {**challenge_card(c), "approval_status": c.approval_status, "review_note": c.review_note,
            "background": c.background, "success_looks_like": c.success_looks_like,
            "created_by": names.get(c.created_by_id), "reviewed_by": names.get(c.reviewed_by_id),
            "reviewed_at": _iso(c.reviewed_at), "created_by_id": c.created_by_id,
            "opens_at": _iso(c.opens_at), "closes_at": _iso(c.closes_at)}


def _card(db: Session, c: Challenge) -> dict:
    return _admin_card(c, _names_for(db, [c]))


@router.get("/challenges")
def list_challenges(search: Optional[str] = None, source: list[str] = Query(default=[]),
                    horizon: list[str] = Query(default=[]), type: list[str] = Query(default=[]),
                    db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    q = (select(Challenge).join(Horizon, Challenge.horizon_id == Horizon.id)
         .where(Challenge.approval_status == APPROVED).order_by(Challenge.sort_order))
    if source:
        q = q.where(Challenge.source.in_(source))
    if horizon:
        q = q.where(Horizon.name.in_(horizon))
    if type:
        q = q.where(Challenge.types.any(InnovationType.name.in_(type)))
    if search and search.strip():
        like = f"%{search.strip()}%"
        q = q.where(or_(Challenge.title.ilike(like), Challenge.how_might_we.ilike(like),
                        Challenge.background.ilike(like), Challenge.sponsor.ilike(like),
                        Challenge.source.ilike(like), Horizon.name.ilike(like),
                        Challenge.types.any(InnovationType.name.ilike(like))))
    items = [challenge_card(c) for c in db.scalars(q)]
    return {"items": items, "total": len(items)}


@router.get("/challenges/{challenge_id}")
def get_challenge(challenge_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
    c = db.get(Challenge, challenge_id)
    # A challenge that is not approved is invisible, as if it did not exist, except to its author
    # and to whoever approves challenges.
    if not c or (c.approval_status != APPROVED and c.created_by_id != user.id
                 and not has_permission(user, "challenge:approve")):
        raise HTTPException(404, "Challenge not found")
    mine = list(db.scalars(select(Idea).where(Idea.challenge_id == c.id, Idea.owner_id == user.id)
                           .order_by(Idea.id)))
    others = db.scalar(select(func.count()).select_from(Idea).where(
        Idea.challenge_id == c.id, Idea.owner_id != user.id, Idea.status != "Draft"))
    return {**challenge_card(c), "approval_status": c.approval_status, "background": c.background,
            "success_looks_like": c.success_looks_like, "my_ideas": [idea_card(i) for i in mine],
            "colleague_idea_count": others}


# ---------------------------------------------------------------- management
class ChallengeIn(BaseModel):
    title: str = Field("", max_length=160)
    how_might_we: str = Field("", max_length=1000)
    source: str = ""
    horizon: str = ""
    sponsor: str = Field("", max_length=80)
    background: str = Field("", max_length=4000)
    success_looks_like: str = Field("", max_length=4000)
    type_ids: list[int] = []
    is_featured: bool = False
    opens_at: Optional[datetime] = None
    closes_at: Optional[datetime] = None


def _validate(db: Session, p: ChallengeIn) -> tuple[dict, Optional[Horizon], list]:
    errors: dict = {}
    if len(p.title.strip()) < 5:
        errors["title"] = "Give the challenge a clear title (at least 5 characters)."
    if len(p.how_might_we.strip()) < 15:
        errors["how_might_we"] = 'Write the challenge as a "How might we..." question.'
    if p.source not in SOURCES:
        errors["source"] = "Choose where the challenge came from."
    if not p.sponsor.strip():
        errors["sponsor"] = "Name the sponsor (a role or team)."
    horizon = db.scalar(select(Horizon).where(Horizon.name == p.horizon))
    if not horizon:
        errors["horizon"] = "Choose a horizon."
    types = list(db.scalars(select(InnovationType).where(InnovationType.id.in_(p.type_ids)))) if p.type_ids else []
    if len(types) != len(set(p.type_ids)):
        errors["type_ids"] = "One or more innovation types are not valid."
    if p.opens_at and p.closes_at and p.closes_at <= p.opens_at:
        errors["closes_at"] = "The closing date must be after the opening date."
    return errors, horizon, types


@router.get("/admin/challenges")
def manage_list(status: Optional[str] = None, db: Session = Depends(get_db),
                user: User = Depends(require_permission("challenge:propose"))):
    stmt = select(Challenge).order_by(Challenge.id.desc())
    if status in (APPROVED, PENDING, REJECTED):
        stmt = stmt.where(Challenge.approval_status == status)
    rows = list(db.scalars(stmt))
    names = _names_for(db, rows)
    pending = sum(1 for c in rows if c.approval_status == PENDING) if not status else db.scalar(
        select(func.count()).select_from(Challenge).where(Challenge.approval_status == PENDING))
    return {"items": [_admin_card(c, names) for c in rows], "pending_count": pending or 0,
            "can_approve": has_permission(user, "challenge:approve"),
            "sources": SOURCES}


@router.post("/admin/challenges", status_code=201)
def propose(payload: ChallengeIn, request: Request, db: Session = Depends(get_db),
            user: User = Depends(require_permission("challenge:propose"))):
    errors, horizon, types = _validate(db, payload)
    if errors:
        raise HTTPException(422, {"errors": errors})
    auto = has_permission(user, "challenge:approve")
    c = Challenge(
        title=payload.title.strip(), how_might_we=payload.how_might_we.strip(), source=payload.source,
        horizon_id=horizon.id, sponsor=payload.sponsor.strip(), status="OPEN", is_illustrative=False,
        is_featured=payload.is_featured and auto, background=payload.background.strip() or None,
        success_looks_like=payload.success_looks_like.strip() or None,
        sort_order=(db.scalar(select(func.max(Challenge.sort_order))) or 0) + 1,
        types=types, opens_at=payload.opens_at, closes_at=payload.closes_at, created_by_id=user.id,
        approval_status=APPROVED if auto else PENDING,
        reviewed_by_id=user.id if auto else None, reviewed_at=datetime.now() if auto else None)
    db.add(c)
    db.flush()
    record(db, request, user, "challenge.created" if auto else "challenge.proposed",
           f'{"Created" if auto else "Proposed"} challenge "{c.title}"' + ("" if auto else " (awaiting approval)"),
           "challenge", c.id)
    db.commit()
    return _card(db, c)


@router.put("/admin/challenges/{challenge_id}")
def edit(challenge_id: int, payload: ChallengeIn, request: Request, db: Session = Depends(get_db),
         user: User = Depends(require_permission("challenge:propose"))):
    c = db.get(Challenge, challenge_id)
    if not c:
        raise HTTPException(404, "Challenge not found")
    approver = has_permission(user, "challenge:approve")
    if not approver:
        if c.created_by_id != user.id:
            raise HTTPException(403, "You can only edit challenges you proposed.")
        if c.approval_status == APPROVED:
            raise HTTPException(409, "This challenge is already live. Ask a Super admin to change it.")
    errors, horizon, types = _validate(db, payload)
    if errors:
        raise HTTPException(422, {"errors": errors})
    c.title, c.how_might_we, c.source = payload.title.strip(), payload.how_might_we.strip(), payload.source
    c.horizon_id, c.sponsor = horizon.id, payload.sponsor.strip()
    c.background = payload.background.strip() or None
    c.success_looks_like = payload.success_looks_like.strip() or None
    c.types, c.opens_at, c.closes_at = types, payload.opens_at, payload.closes_at
    if approver:
        c.is_featured = payload.is_featured
    elif c.approval_status == REJECTED:
        c.approval_status, c.review_note = PENDING, None       # edited and sent back for review
    record(db, request, user, "challenge.updated", f'Edited challenge "{c.title}"', "challenge", c.id)
    db.commit()
    return _card(db, c)


class ReviewIn(BaseModel):
    note: str = Field("", max_length=400)


def _review(db: Session, request: Request, user: User, challenge_id: int, status: str, note: str) -> dict:
    c = db.get(Challenge, challenge_id)
    if not c:
        raise HTTPException(404, "Challenge not found")
    if c.approval_status != PENDING:
        raise HTTPException(409, f"This challenge is already {c.approval_status.lower()}.")
    if c.created_by_id == user.id:
        raise HTTPException(409, "Someone else must approve a challenge you proposed.")
    c.approval_status, c.reviewed_by_id, c.reviewed_at = status, user.id, datetime.now()
    c.review_note = note.strip() or None
    word = "Approved" if status == APPROVED else "Rejected"
    record(db, request, user, f"challenge.{word.lower()}", f'{word} challenge "{c.title}"'
           + (f": {note.strip()}" if note.strip() else ""), "challenge", c.id)
    db.commit()
    return _card(db, c)


@router.post("/admin/challenges/{challenge_id}/approve")
def approve(challenge_id: int, request: Request, payload: ReviewIn = ReviewIn(), db: Session = Depends(get_db),
            user: User = Depends(require_permission("challenge:approve"))):
    return _review(db, request, user, challenge_id, APPROVED, payload.note)


@router.post("/admin/challenges/{challenge_id}/reject")
def reject(challenge_id: int, payload: ReviewIn, request: Request, db: Session = Depends(get_db),
           user: User = Depends(require_permission("challenge:approve"))):
    if len(payload.note.strip()) < 5:
        raise HTTPException(422, {"errors": {"note": "Say why, so the author can fix it."}})
    return _review(db, request, user, challenge_id, REJECTED, payload.note)
