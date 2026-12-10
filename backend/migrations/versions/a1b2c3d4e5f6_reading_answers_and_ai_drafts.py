"""reading answers and AI drafts

Revision ID: a1b2c3d4e5f6
Revises: f0a2roles0002
Create Date: 2026-12-09

* lms_reading_answers: what a learner answered in a lesson's reading activity.
* lms_ai_drafts: readings and lesson improvements the AI writes in the background, held until an
  administrator keeps or discards them.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'a1b2c3d4e5f6'
down_revision: Union[str, None] = 'f0a2roles0002'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'lms_reading_answers',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('lesson_id', sa.Integer(), sa.ForeignKey('lms_lessons.id', ondelete='CASCADE'), nullable=False),
        sa.Column('question_id', sa.Integer(), nullable=False),
        sa.Column('option', sa.String(length=4), nullable=False),
        sa.Column('correct', sa.Boolean(), nullable=False),
        sa.Column('first_correct', sa.Boolean(), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('answered_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.UniqueConstraint('user_id', 'lesson_id', 'question_id', name='uq_reading_answer'),
    )
    op.create_index('ix_lms_reading_answers_user_id', 'lms_reading_answers', ['user_id'])
    op.create_index('ix_lms_reading_answers_lesson_id', 'lms_reading_answers', ['lesson_id'])
    op.create_table(
        'lms_ai_drafts',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('course_id', sa.Integer(), sa.ForeignKey('lms_courses.id', ondelete='CASCADE'), nullable=False),
        sa.Column('lesson_id', sa.Integer(), sa.ForeignKey('lms_lessons.id', ondelete='CASCADE'), nullable=False),
        sa.Column('kind', sa.String(length=20), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False, server_default='queued'),
        sa.Column('state', sa.String(length=20), nullable=True),
        sa.Column('text', sa.Text(), nullable=True),
        sa.Column('result', sa.JSON(), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('requested_by_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.Column('started_at', sa.DateTime(), nullable=True),
        sa.Column('finished_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_lms_ai_drafts_course_id', 'lms_ai_drafts', ['course_id'])
    op.create_index('ix_lms_ai_drafts_lesson_id', 'lms_ai_drafts', ['lesson_id'])
    op.create_index('ix_lms_ai_drafts_status', 'lms_ai_drafts', ['status'])


def downgrade() -> None:
    op.drop_table('lms_ai_drafts')
    op.drop_table('lms_reading_answers')
