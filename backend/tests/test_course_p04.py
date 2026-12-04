"""Course 4 and the Academy levels. Run with the rest: pytest -q"""
from pathlib import Path

import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.lms_models import Assessment, Course
from course_builder import pick_owner, remove_existing
from courses import p04_problem_definition as p04
from app.routers.lms_admin import DIFFICULTIES


def test_academy_levels_are_valid_and_old_levels_still_work():
    for level in ("Explorer", "Associate", "Practitioner", "Champion",
                  "Foundation", "Intermediate", "Advanced"):
        assert level in DIFFICULTIES
    assert max(len(level) for level in DIFFICULTIES) <= 20   # courses.difficulty is String(20)


def test_course_text_has_no_em_or_en_dashes():
    for path in (Path(p04.__file__), Path(p04.__file__).parent / "make_p04_media.py"):
        text = path.read_text(encoding="utf-8")
        assert "—" not in text and "–" not in text, path.name


def test_course_4_builds_with_the_expected_shape():
    with SessionLocal() as db:
        if db.scalar(select(Course.id).where(Course.title == p04.TITLE)):
            pytest.skip("Course 4 is already loaded. Leaving it alone.")
        try:
            course = p04.build(db, pick_owner(db), p04.MEDIA, publish=True)
            db.commit()
            lessons = [item for m in course.modules for item in m.lessons]
            assert course.difficulty == "Associate" and course.category == "Human-Centred Design"
            assert len(lessons) == 7 and lessons[-1].lesson_type == "assessment"
            assert 28 <= course.estimated_minutes <= 32
            quiz = db.scalar(select(Assessment).where(Assessment.course_id == course.id))
            assert quiz.lesson_id == lessons[-1].id and quiz.pass_percent == 70 and quiz.max_attempts == 3
            assert len(quiz.questions) == 8
            kinds = {q.kind for q in quiz.questions}
            assert kinds == {"single", "truefalse", "multiple"}
            assert all(q.explanation for q in quiz.questions)
        finally:
            remove_existing(db, p04.TITLE)
