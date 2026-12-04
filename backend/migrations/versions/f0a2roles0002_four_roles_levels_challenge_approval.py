"""four roles, Academy levels and challenge approval

Revision ID: f0a2roles0002
Revises: f0a1merge001
Create Date: 2026-12-02

* Roles: the old InnovationAdmin (everything) becomes SuperAdmin. CourseAuthor and
  LearningAdmin become InnovationAdmin. Employees are unchanged. ITAdmin is new.
  This runs once, here, so the name InnovationAdmin is never converted twice.
* users.level (default Explorer) and the level_changes history.
* challenges: approval status and who created/reviewed each one. Existing challenges are Approved.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'f0a2roles0002'
down_revision: Union[str, None] = 'f0a1merge001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("UPDATE users SET role = 'SuperAdmin' WHERE role = 'InnovationAdmin'")
    op.execute("UPDATE users SET role = 'InnovationAdmin' WHERE role IN ('CourseAuthor', 'LearningAdmin')")

    op.add_column('users', sa.Column('level', sa.String(length=20), nullable=False, server_default='Explorer'))
    op.create_table(
        'level_changes',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('from_level', sa.String(length=20), nullable=False),
        sa.Column('to_level', sa.String(length=20), nullable=False),
        sa.Column('reason', sa.String(length=400), nullable=False),
        sa.Column('changed_by_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
    )
    op.create_index('ix_level_changes_user_id', 'level_changes', ['user_id'])

    op.add_column('challenges', sa.Column('approval_status', sa.String(length=20), nullable=False,
                                          server_default='Approved'))
    op.add_column('challenges', sa.Column('created_by_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=True))
    op.add_column('challenges', sa.Column('reviewed_by_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=True))
    op.add_column('challenges', sa.Column('reviewed_at', sa.DateTime(), nullable=True))
    op.add_column('challenges', sa.Column('review_note', sa.String(length=400), nullable=True))


def downgrade() -> None:
    # The role merge cannot be reversed reliably (CourseAuthor and LearningAdmin became one role).
    raise NotImplementedError("Restore the database from a backup instead (backup.py / restore.py).")
