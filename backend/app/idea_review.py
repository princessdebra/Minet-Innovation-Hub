"""Moving an idea through its stages, and sending it back to its owner.

Stages (constants.IDEA_PIPELINE): Source (submitted) > Validate > Incubate > Build > Pilot > Launch > Scale.
An idea that does not pass a stage is returned: it stays at that stage, its status becomes
"Needs clarification", and the owner is notified with the reviewer's note. When the owner resubmits,
it comes back to the same stage for another look.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config
from .constants import IDEA_PIPELINE
from .engagement import notifications, settings as eng_settings
from .engagement.events import get_prefs
from .models import Idea, IdeaStageEvent, Stage, User

REVIEWABLE = ("Submitted", "In review")


def stage_named(db: Session, name: str) -> Stage:
    return db.scalar(select(Stage).where(Stage.name == name))


def _position(idea: Idea) -> int:
    return IDEA_PIPELINE.index(idea.stage.name) if idea.stage.name in IDEA_PIPELINE else -1


def log_event(db: Session, idea: Idea, action: str, actor: Optional[User], *, note: str | None = None,
              from_stage: Stage | None = None, to_stage: Stage | None = None) -> IdeaStageEvent:
    ev = IdeaStageEvent(idea_id=idea.id, action=action, note=note or None, actor_id=actor.id if actor else None,
                        from_stage_id=from_stage.id if from_stage else None,
                        to_stage_id=to_stage.id if to_stage else None, created_at=datetime.now())
    db.add(ev)
    db.flush()
    return ev


def _require_reviewable(idea: Idea) -> None:
    if idea.status not in REVIEWABLE:
        raise HTTPException(409, f"This idea is {idea.status.lower()}, so it cannot be moved on right now.")
    if _position(idea) < 0:
        raise HTTPException(409, "This idea is at a stage outside the idea path.")


def _notify(db: Session, idea: Idea, rule: str, event_id: int, context: dict, link: str) -> None:
    owner = idea.owner
    notifications.create(db, user=owner, prefs=get_prefs(db, owner.id), cfg=eng_settings.get_all(db),
                         rule_key=rule, dedupe_key=f"{rule}:{idea.id}:{event_id}",
                         context={"idea": idea.title, **context}, link=link)


def advance(db: Session, idea: Idea, actor: User, note: str = "") -> IdeaStageEvent:
    _require_reviewable(idea)
    pos = _position(idea)
    if pos >= len(IDEA_PIPELINE) - 1:
        raise HTTPException(409, "This idea is at the last stage. Mark it complete instead.")
    previous, target = idea.stage, stage_named(db, IDEA_PIPELINE[pos + 1])
    idea.stage_id, idea.stage = target.id, target
    idea.status = "In review"
    idea.next_label = "Next action"
    idea.next_text = f"With the Innovation team at {target.name}"
    ev = log_event(db, idea, "advanced", actor, note=note.strip(), from_stage=previous, to_stage=target)
    _notify(db, idea, "innovation.idea_advanced", ev.id,
            {"stage": target.name, "previous": previous.name if previous.name != "Source" else "Submission",
             "note": note.strip()}, "/workspace")
    return ev


def return_to_owner(db: Session, idea: Idea, actor: User, note: str) -> IdeaStageEvent:
    _require_reviewable(idea)
    note = note.strip()
    if len(note) < 10:
        raise HTTPException(422, "Tell the owner what to change (at least 10 characters).")
    stage = idea.stage
    idea.status = "Needs clarification"
    idea.next_label = "Your action"
    idea.next_text = f"Update your idea and resubmit: {note}"[:240]
    idea.action_label = "Update and resubmit"
    ev = log_event(db, idea, "returned", actor, note=note, from_stage=stage, to_stage=stage)
    _notify(db, idea, "innovation.idea_returned", ev.id,
            {"stage": "Submission" if stage.name == "Source" else stage.name, "note": note},
            f"/ideas/new?draft={idea.id}")
    return ev


def complete(db: Session, idea: Idea, actor: User, note: str = "") -> IdeaStageEvent:
    _require_reviewable(idea)
    if _position(idea) != len(IDEA_PIPELINE) - 1:
        raise HTTPException(409, f"Only ideas at {IDEA_PIPELINE[-1]} can be completed.")
    idea.status = "Completed"
    idea.next_label, idea.next_text, idea.action_label = "Outcome", "Scaled across the business", None
    return log_event(db, idea, "completed", actor, note=note.strip(), from_stage=idea.stage, to_stage=idea.stage)


def archive(db: Session, idea: Idea, actor: Optional[User], note: str = "", *, by_owner: bool = False,
            automatic: bool = False) -> IdeaStageEvent:
    """Archive an idea that was sent back to its owner and is not going to be updated."""
    if idea.status != "Needs clarification":
        raise HTTPException(409, "Only an idea that is back with its owner can be archived.")
    note = note.strip()
    idea.status = "Archived"
    idea.next_label, idea.next_text, idea.action_label = "Archived", (note or "Archived")[:240], None
    ev = log_event(db, idea, "archived", actor, note=note, from_stage=idea.stage, to_stage=idea.stage)
    if not by_owner:
        who = ("It was not updated within the allowed time." if automatic
               else "The Innovation team archived it.")
        _notify(db, idea, "innovation.idea_archived", ev.id,
                {"stage": idea.stage.name, "note": f"{who} {note}".strip()}, "/workspace")
    return ev


def restore(db: Session, idea: Idea, actor: User, note: str = "") -> IdeaStageEvent:
    """Bring an archived idea back to its owner so they can update and resubmit it."""
    if idea.status != "Archived":
        raise HTTPException(409, "This idea is not archived.")
    note = note.strip()
    idea.status = "Needs clarification"
    idea.next_label = "Your action"
    idea.next_text = f"Update your idea and resubmit: {note}"[:240] if note else "Update your idea and resubmit"
    idea.action_label = "Update and resubmit"
    ev = log_event(db, idea, "restored", actor, note=note, from_stage=idea.stage, to_stage=idea.stage)
    _notify(db, idea, "innovation.idea_returned", ev.id,
            {"stage": "Submission" if idea.stage.name == "Source" else idea.stage.name,
             "note": note or "This idea was restored from the archive. Update it and resubmit when you are ready."},
            f"/ideas/new?draft={idea.id}")
    return ev


def archive_stale(db: Session, now: Optional[datetime] = None) -> int:
    """Archive ideas that have waited with their owner longer than IDEA_RETURN_ARCHIVE_DAYS (0 = never)."""
    days = config._int("IDEA_RETURN_ARCHIVE_DAYS", 30)
    if days <= 0:
        return 0
    cutoff = (now or datetime.now()) - timedelta(days=days)
    count = 0
    for idea in db.scalars(select(Idea).where(Idea.status == "Needs clarification")):
        sent = db.scalar(select(IdeaStageEvent.created_at).where(
            IdeaStageEvent.idea_id == idea.id, IdeaStageEvent.action.in_(("returned", "restored")))
            .order_by(IdeaStageEvent.id.desc()))
        if sent and sent <= cutoff:
            archive(db, idea, None, f"No update for {days} days.", automatic=True)
            count += 1
    if count:
        db.commit()
    return count


def history(db: Session, idea: Idea) -> list[dict]:
    rows = db.scalars(select(IdeaStageEvent).where(IdeaStageEvent.idea_id == idea.id)
                      .order_by(IdeaStageEvent.id))
    return [{"id": e.id, "action": e.action, "note": e.note,
             "from_stage": e.from_stage.name if e.from_stage else None,
             "to_stage": e.to_stage.name if e.to_stage else None,
             "by": e.actor.name if e.actor else None,
             "at": e.created_at.isoformat() if e.created_at else None} for e in rows]


def latest_feedback(db: Session, idea: Idea) -> Optional[dict]:
    """The reviewer's most recent return note, shown to the owner while the idea is back with them."""
    if idea.status != "Needs clarification":
        return None
    ev = db.scalar(select(IdeaStageEvent).where(IdeaStageEvent.idea_id == idea.id,
                                                IdeaStageEvent.action == "returned")
                   .order_by(IdeaStageEvent.id.desc()))
    if not ev:
        return None
    return {"note": ev.note, "stage": ev.from_stage.name if ev.from_stage else None,
            "by": ev.actor.name if ev.actor else None, "at": ev.created_at.isoformat() if ev.created_at else None}
