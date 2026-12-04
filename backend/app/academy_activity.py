"""Audit-trail helpers for learner actions in the Academy.

The LMS endpoints are idempotent (opening a lesson twice, claiming a certificate
twice), so these helpers compare state before and after an action and only log
real transitions: first enrolment, a lesson newly completed, a course newly
completed, a certificate newly earned.
"""
from typing import Optional

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .activity import record
from .lms_models import Certificate, Course, Enrollment, Lesson, LessonProgress
from .models import User


def snapshot(db: Session, user_id: int, course_id: int, lesson_id: Optional[int] = None) -> dict:
    """State of a learner's progress, taken before the action runs."""
    enrollment = db.scalar(select(Enrollment).where(
        Enrollment.user_id == user_id, Enrollment.course_id == course_id))
    lesson_status = None
    if enrollment and lesson_id:
        lesson_status = db.scalar(select(LessonProgress.status).where(
            LessonProgress.enrollment_id == enrollment.id, LessonProgress.lesson_id == lesson_id))
    has_certificate = db.scalar(select(Certificate.id).where(
        Certificate.user_id == user_id, Certificate.course_id == course_id,
        Certificate.revoked_at.is_(None))) is not None
    return {"enrolled": enrollment is not None,
            "course_status": enrollment.status if enrollment else None,
            "lesson_status": lesson_status, "has_certificate": has_certificate}


def log_progress(db: Session, request: Request, user: User, course: Course, before: dict, *,
                 enrollment: Optional[Enrollment] = None, lesson: Optional[Lesson] = None,
                 lesson_status: Optional[str] = None, certificate: Optional[Certificate] = None) -> None:
    """Record whatever changed since `before`. The caller commits."""
    if enrollment is not None and not before["enrolled"]:
        record(db, request, user, "academy.course_enrolled", f'Enrolled on "{course.title}"', "course", course.id)
    if lesson is not None and lesson_status == "completed" and before["lesson_status"] != "completed":
        record(db, request, user, "academy.lesson_completed",
               f'Completed lesson "{lesson.title}" in "{course.title}"', "lesson", lesson.id)
    if enrollment is not None and enrollment.status == "completed" and before["course_status"] != "completed":
        record(db, request, user, "academy.course_completed", f'Completed course "{course.title}"',
               "course", course.id)
    if certificate is not None and not before["has_certificate"]:
        record(db, request, user, "academy.certificate_earned",
               f'Earned certificate {certificate.certificate_number} for "{course.title}"',
               "certificate", certificate.id)
