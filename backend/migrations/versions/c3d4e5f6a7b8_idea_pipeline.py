"""idea pipeline: Validate, Incubate, Build, Pilot, Launch, Scale and the stage history

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-12-16

* Six new stages for ideas. The older stages stay, because experiments use them.
* Ideas that were being assessed move to Validate.
* idea_stage_events records each submission, advance, return and completion.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'c3d4e5f6a7b8'
down_revision: Union[str, None] = 'b2c3d4e5f6a7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEW = [
    ("Validate", "Check the problem is real, the fit is strategic and the idea has a clear owner."),
    ("Incubate", "Shape the concept, test the assumptions and form a team."),
    ("Build", "Build the first working version of the solution."),
    ("Pilot", "Try it with a small, real group and measure what happens."),
    ("Launch", "Release it to its intended users."),
    ("Scale", "Grow what works across the business."),
]


def upgrade() -> None:
    conn = op.get_bind()
    top = conn.execute(sa.text("SELECT COALESCE(MAX(sort_order), 0) FROM stages")).scalar()
    for i, (name, desc) in enumerate(NEW, 1):
        conn.execute(sa.text(
            "INSERT INTO stages (name, description, sort_order) "
            "SELECT CAST(:n AS varchar), CAST(:d AS varchar), CAST(:o AS integer) "
            "WHERE NOT EXISTS (SELECT 1 FROM stages WHERE name = CAST(:n AS varchar))"),
            {"n": name, "d": desc, "o": top + i})
    conn.execute(sa.text(
        "UPDATE ideas SET stage_id = (SELECT id FROM stages WHERE name = 'Validate') "
        "WHERE stage_id = (SELECT id FROM stages WHERE name = 'Assess')"))
    op.create_table(
        'idea_stage_events',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('idea_id', sa.Integer(), sa.ForeignKey('ideas.id', ondelete='CASCADE'), nullable=False),
        sa.Column('action', sa.String(length=20), nullable=False),
        sa.Column('from_stage_id', sa.Integer(), sa.ForeignKey('stages.id'), nullable=True),
        sa.Column('to_stage_id', sa.Integer(), sa.ForeignKey('stages.id'), nullable=True),
        sa.Column('note', sa.Text(), nullable=True),
        sa.Column('actor_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
    )
    op.create_index('ix_idea_stage_events_idea_id', 'idea_stage_events', ['idea_id'])


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text(
        "UPDATE ideas SET stage_id = (SELECT id FROM stages WHERE name = 'Assess') "
        "WHERE stage_id IN (SELECT id FROM stages WHERE name IN "
        "('Validate','Incubate','Build','Pilot','Launch','Scale'))"))
    op.drop_index('ix_idea_stage_events_idea_id', table_name='idea_stage_events')
    op.drop_table('idea_stage_events')
    conn.execute(sa.text("DELETE FROM stages WHERE name IN "
                         "('Validate','Incubate','Build','Pilot','Launch','Scale')"))
