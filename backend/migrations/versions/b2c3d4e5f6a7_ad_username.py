"""Active Directory username on users (matched at sign-in, independent of the email address)

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'b2c3d4e5f6a7'
down_revision: Union[str, None] = 'a1b2c3d4e5f6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("ad_username", sa.String(length=80), nullable=True))
    op.create_index("ix_users_ad_username", "users", ["ad_username"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_users_ad_username", table_name="users")
    op.drop_column("users", "ad_username")
