"""Audit trail helper. Never log passwords or other secrets in `summary`."""
from typing import Optional

from fastapi import Request
from sqlalchemy.orm import Session

from .models import ActivityLog, User


def client_ip(request: Optional[Request]) -> Optional[str]:
    if request is None:
        return None
    forwarded = request.headers.get("x-forwarded-for")  # set by our own reverse proxy (nginx)
    if forwarded:
        # The proxy APPENDS the address it saw. Anything before that was supplied by the caller and
        # can be forged, so the last entry is the only one that can be trusted.
        return forwarded.split(",")[-1].strip()[:45]
    return request.client.host[:45] if request.client else None


def record(db: Session, request: Optional[Request], user: Optional[User], action: str, summary: str,
           entity_type: Optional[str] = None, entity_id: Optional[int] = None,
           actor_email: Optional[str] = None) -> None:
    """Add an activity row to the current transaction (the caller commits)."""
    db.add(ActivityLog(
        user_id=user.id if user else None,
        actor_email=(actor_email or (user.email if user else None)),
        action=action, category=action.split(".")[0], summary=summary[:400],
        entity_type=entity_type, entity_id=entity_id, ip=client_ip(request)))
