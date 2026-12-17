"""The idea path: submitted > Validate > Incubate > ..., and back to the owner with a note."""
import pytest
from sqlalchemy import delete, select

from app.constants import IDEA_PIPELINE
from app.db import SessionLocal
from app.engagement_models import ActivityEvent, EmailDelivery, Notification
from app.models import ActivityLog, Idea
from helpers import ALEX, PETER, login, user_id

BODY = {"title": "Pipeline test idea", "problem": "Customers wait too long.", "solution": "Show status.",
        "expected_value": "Fewer calls", "horizon": "Core", "type_ids": [1], "submit": True}


@pytest.fixture(autouse=True)
def clean_up():
    """The tests share a seeded database: leave nothing behind (ideas move other tests' counts)."""
    yield
    with SessionLocal() as db:
        ids = list(db.scalars(select(Idea.id).where(Idea.title == BODY["title"])))
        if ids:
            notes = select(Notification.id).where(Notification.dedupe_key.op("~")(
                "^innovation\\.idea_(returned|advanced|archived):(" + "|".join(map(str, ids)) + "):"))
            db.execute(delete(EmailDelivery).where(EmailDelivery.notification_id.in_(notes)))
            db.execute(delete(Notification).where(Notification.id.in_(notes)))
            db.execute(delete(ActivityEvent).where(ActivityEvent.ref_type == "idea", ActivityEvent.ref_id.in_(ids)))
            db.execute(delete(ActivityLog).where(ActivityLog.entity_type == "idea", ActivityLog.entity_id.in_(ids)))
            db.execute(delete(Idea).where(Idea.id.in_(ids)))
            db.commit()


def _submit(alex):
    r = alex.post("/api/ideas", json=BODY)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_idea_moves_through_every_stage_and_completes():
    alex, peter = login(*ALEX), login(*PETER)
    idea_id = _submit(alex)
    seen = []
    for expected in IDEA_PIPELINE[1:]:
        r = peter.post(f"/api/admin/ideas/{idea_id}/advance", json={"note": "Looks good"})
        assert r.status_code == 200, r.text
        seen.append(r.json()["stage"])
        assert expected == r.json()["stage"]
    assert peter.post(f"/api/admin/ideas/{idea_id}/advance", json={}).status_code == 409
    done = peter.post(f"/api/admin/ideas/{idea_id}/complete", json={})
    assert done.status_code == 200 and done.json()["status"] == "Completed"
    actions = [h["action"] for h in done.json()["history"]]
    assert actions[0] == "submitted" and actions.count("advanced") == 6 and actions[-1] == "completed"


def test_return_notifies_owner_and_resubmit_comes_back_to_the_same_stage():
    alex, peter = login(*ALEX), login(*PETER)
    idea_id = _submit(alex)
    peter.post(f"/api/admin/ideas/{idea_id}/advance", json={})              # now at Validate
    assert peter.post(f"/api/admin/ideas/{idea_id}/return", json={"note": "no"}).status_code == 422
    r = peter.post(f"/api/admin/ideas/{idea_id}/return", json={"note": "Add the cost estimate and a sponsor."})
    assert r.status_code == 200 and r.json()["status"] == "Needs clarification"

    with SessionLocal() as db:
        note = db.scalar(select(Notification).where(
            Notification.user_id == user_id(ALEX[0]), Notification.rule == "innovation.idea_returned")
            .order_by(Notification.id.desc()))
        assert note and "cost estimate" in note.body and "Validate" in note.body
        assert note.link == f"/ideas/new?draft={idea_id}"

    mine = alex.get(f"/api/ideas/{idea_id}").json()
    assert mine["can_edit"] and mine["feedback"]["note"].startswith("Add the cost") and mine["stage"] == "Validate"
    # Can't be moved while it is with the owner.
    assert peter.post(f"/api/admin/ideas/{idea_id}/advance", json={}).status_code == 409

    again = alex.put(f"/api/ideas/{idea_id}", json={**BODY, "solution": "Show status and cost."})
    assert again.status_code == 200 and again.json()["status"] == "In review"
    detail = peter.get(f"/api/admin/ideas/{idea_id}").json()
    assert detail["stage"] == "Validate" and detail["history"][-1]["action"] == "resubmitted"


def test_employees_cannot_review():
    alex = login(*ALEX)
    idea_id = _submit(alex)
    assert alex.post(f"/api/admin/ideas/{idea_id}/advance", json={}).status_code == 403
    assert alex.post(f"/api/admin/ideas/{idea_id}/return", json={"note": "x" * 20}).status_code == 403


def test_returned_idea_can_be_archived_restored_and_auto_archives():
    from datetime import datetime, timedelta
    from app import idea_review
    from app.models import IdeaStageEvent
    alex, peter = login(*ALEX), login(*PETER)
    idea_id = _submit(alex)
    assert peter.post(f"/api/admin/ideas/{idea_id}/archive", json={}).status_code == 409   # not sent back yet
    peter.post(f"/api/admin/ideas/{idea_id}/return", json={"note": "Please add more evidence."})
    r = peter.post(f"/api/admin/ideas/{idea_id}/archive", json={"note": "Owner went quiet."})
    assert r.status_code == 200 and r.json()["status"] == "Archived"
    assert alex.put(f"/api/ideas/{idea_id}", json=BODY).status_code == 409                    # cannot edit while archived
    hidden = [i["id"] for i in peter.get("/api/admin/ideas").json()["items"]]
    shown = [i["id"] for i in peter.get("/api/admin/ideas?status=Archived").json()["items"]]
    assert idea_id not in hidden and idea_id in shown

    back = peter.post(f"/api/admin/ideas/{idea_id}/restore", json={"note": "Try again with evidence."})
    assert back.status_code == 200 and back.json()["status"] == "Needs clarification"

    # the owner can set it aside too
    assert alex.post(f"/api/ideas/{idea_id}/archive").json()["status"] == "Archived"
    peter.post(f"/api/admin/ideas/{idea_id}/restore", json={})

    # and it archives itself after the waiting period
    with SessionLocal() as db:
        ev = db.scalar(select(IdeaStageEvent).where(IdeaStageEvent.idea_id == idea_id,
                                                    IdeaStageEvent.action == "restored").order_by(IdeaStageEvent.id.desc()))
        ev.created_at = datetime.now() - timedelta(days=45)
        db.commit()
        assert idea_review.archive_stale(db) >= 1
    assert peter.get(f"/api/admin/ideas/{idea_id}").json()["status"] == "Archived"
