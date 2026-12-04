from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..activity import record
from ..db import get_db
from ..security import get_current_user

router = APIRouter(prefix="/api/activity", tags=["activity"])


class ViewIn(BaseModel):
    path: str = Field(max_length=200)


@router.post("/view", status_code=204)
def page_view(payload: ViewIn, request: Request, db: Session = Depends(get_db), user=Depends(get_current_user)):
    if payload.path.startswith("/"):
        record(db, request, user, "navigation.page_view", payload.path)
        db.commit()
