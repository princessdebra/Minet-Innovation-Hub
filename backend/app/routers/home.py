from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..lms_models import Course, Enrollment
from ..models import Challenge, Experiment, Idea
from ..security import get_current_user
from ..serializers import challenge_card, fmt_date, user_out
from ..services import plural

router = APIRouter(prefix="/api", tags=["home"])


@router.get("/home")
def home(db: Session = Depends(get_db), user=Depends(get_current_user)):
    ideas = list(db.scalars(select(Idea).where(Idea.owner_id == user.id, Idea.is_duplicate.is_(False))
                            .order_by(Idea.id)))
    exps = list(db.scalars(select(Experiment).where(Experiment.owner_id == user.id).order_by(Experiment.id)))
    in_progress = db.execute(
        select(Enrollment, Course).join(Course, Course.id == Enrollment.course_id)
        .where(Enrollment.user_id == user.id, Enrollment.status == "in_progress",
               Course.status == "published")
        .order_by(func.coalesce(Enrollment.last_accessed_at, Enrollment.enrolled_at).desc())).all()
    lead = in_progress[0] if in_progress else None

    actions = [i.action_label for i in ideas if i.action_label]
    actions += [e.action_label for e in exps if e.action_label]
    if lead:
        actions.append(f"Continue {lead[1].title}")

    dates = [e.next_decision_date for e in exps if e.next_decision_date]
    approved = Challenge.approval_status == "Approved"
    featured = db.scalar(select(Challenge).where(Challenge.is_featured.is_(True), approved)) or \
        db.scalar(select(Challenge).where(approved).order_by(Challenge.sort_order))
    challenge_count = db.scalar(select(func.count()).select_from(Challenge).where(approved))
    return {
        "user": user_out(user),
        "tiles": {
            "ideas": {"count": len(ideas), "items": [{"title": i.title, "status": i.status} for i in ideas]},
            "experiments": {"count": len(exps),
                            "items": [{"title": e.title, "status": e.stage.name.upper()} for e in exps],
                            "next_review": fmt_date(min(dates)) if dates else None},
            "learning": {"percent": lead[0].progress_percent if lead else 0,
                         "title": lead[1].title if lead else "No course in progress",
                         "in_progress_text": f"{plural(len(in_progress), 'course')} in progress"},
            "next_actions": {"count": len(actions), "items": actions},
        },
        "featured_challenge": challenge_card(featured) if featured else None,
        "challenge_count": challenge_count,
    }
