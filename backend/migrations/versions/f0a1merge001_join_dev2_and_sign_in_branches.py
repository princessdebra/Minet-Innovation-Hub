"""join the engagement/video branch and the sign-in branch

Revision ID: f0a1merge001
Revises: a7c3e91d4b20, e5f1c8a92b03
Create Date: 2026-12-02

No schema change. Two lines of migrations grew from 89e516e196d7 (sign-in and activity log on
one side, engagement, narrated video and AI review on the other). This joins them.
"""
from typing import Sequence, Union

revision: str = 'f0a1merge001'
down_revision: Union[str, Sequence[str], None] = ('a7c3e91d4b20', 'e5f1c8a92b03')
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
