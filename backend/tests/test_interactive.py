"""Interactive activities from the AI are kept as generated and run in a locked-down frame."""
from __future__ import annotations

from helpers import ALEX, admin_client, login

from app.db import SessionLocal
from app.lms_models import ContentBlock, Lesson
from tests.test_lms import ADMIN, _add_lesson, _publish, course  # noqa: F401

client = admin_client()
PAGE = "<div id='d'>Step 1 of 5</div><script>document.getElementById('d').textContent='ok'</script>"


def _widget(lesson_id: int) -> int:
    with SessionLocal() as db:
        block = ContentBlock(lesson_id=lesson_id, block_type="interactive", title="Five stages",
                             data={"widget": PAGE, "widget_type": "diagram", "text": "Step 1 of 5"},
                             position=50)
        db.add(block)
        db.commit()
        return block.id


def test_the_page_is_served_with_its_script_but_cannot_reach_the_site(course):
    _, lesson_id = _add_lesson(course["id"])
    block_id = _widget(lesson_id)
    _publish(course["id"])
    learner = login(*ALEX)
    page = learner.get(f"/api/lms/lessons/{lesson_id}").json()
    block = next(b for b in page["lesson"]["blocks"] if b["block_type"] == "interactive")
    assert "widget" not in block["data"] and block["data"]["widget_url"] == f"/api/lms/blocks/{block_id}/widget"
    r = learner.get(block["data"]["widget_url"])
    assert r.status_code == 200 and "<script>" in r.text           # kept as generated
    csp = r.headers["content-security-policy"]
    assert "connect-src 'none'" in csp and "default-src 'none'" in csp and "frame-ancestors 'self'" in csp
    assert r.headers["x-frame-options"] == "SAMEORIGIN"


def test_an_unpublished_activity_is_for_editors_only(course):
    _, lesson_id = _add_lesson(course["id"])
    block_id = _widget(lesson_id)                                    # the course is still a draft
    assert client.get(f"/api/lms/blocks/{block_id}/widget").status_code == 200
    assert login(*ALEX).get(f"/api/lms/blocks/{block_id}/widget").status_code == 404


def test_a_lesson_stops_saying_needs_review_when_its_flagged_block_is_deleted(course):
    _, lesson_id = _add_lesson(course["id"])
    with SessionLocal() as db:
        db.get(Lesson, lesson_id).needs_review = True
        block = ContentBlock(lesson_id=lesson_id, block_type="unsupported", title="x", data={},
                             position=60, needs_review=True)
        db.add(block)
        db.commit()
        block_id = block.id
    assert client.delete(f"{ADMIN}/blocks/{block_id}").status_code == 204
    with SessionLocal() as db:
        assert db.get(Lesson, lesson_id).needs_review is False
