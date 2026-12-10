from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..db import get_db
from ..security import get_current_user
from ..services import leaderboard_rows, plural

router = APIRouter(prefix="/api", tags=["leaderboard"])


@router.get("/leaderboard")
def leaderboard(tab: str = Query("learning", pattern="^(learning|ideas)$"),
                limit: int | None = Query(None, ge=1, le=100),
                db: Session = Depends(get_db), user=Depends(get_current_user)):
    rows = leaderboard_rows(db, tab)
    entries = [{**r, "is_me": r["user_id"] == user.id} for r in (rows[:limit] if limit else rows)]
    me = next((r for r in rows if r["user_id"] == user.id), None)
    summary = None
    if me:
        n = me["value"]
        count_text = plural(n, "completed course") if tab == "learning" else \
            f"{n} {'idea' if n == 1 else 'ideas'} submitted"
        summary = f"Rank {me['rank']} \u00b7 {count_text}"
    return {
        "tab": tab, "period": "All time",
        "column_label": "Completed courses" if tab == "learning" else "Ideas submitted",
        "entries": entries,
        # Platform admins are not ranked, so `me` is null for them.
        "me": {"rank": me["rank"], "name": me["name"], "initials": me["initials"],
               "value": me["value"], "summary": summary} if me else None,
        "total": len(rows),
        "note": ("Learning counts Academy courses you have finished, not progress on courses in progress. Ideas exclude drafts and "
                 "duplicates; submission volume is not quality or business impact."),
    }
