"""add sign-in accounts, sessions and the activity log

Revision ID: a7c3e91d4b20
Revises: 89e516e196d7
Create Date: 2026-11-26

Safe on a database that already has users: new non-null columns get server
defaults, existing accounts keep working as Employees, and they have no
password until an Innovation Admin sets one: run `python create_admin.py you@example.com`
after upgrading, then reset passwords from the admin console.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'a7c3e91d4b20'
down_revision: Union[str, None] = '89e516e196d7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('users', sa.Column('password_hash', sa.String(length=255), nullable=True))
    op.add_column('users', sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.text('1')))
    op.add_column('users', sa.Column('must_change_password', sa.Boolean(), nullable=False, server_default=sa.text('0')))
    op.add_column('users', sa.Column('failed_attempts', sa.Integer(), nullable=False, server_default=sa.text('0')))
    op.add_column('users', sa.Column('locked_until', sa.DateTime(), nullable=True))
    op.add_column('users', sa.Column('last_login_at', sa.DateTime(), nullable=True))
    op.add_column('users', sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False))
    op.add_column('users', sa.Column('created_by_id', sa.Integer(), nullable=True))
    op.create_foreign_key('fk_users_created_by', 'users', 'users', ['created_by_id'], ['id'])

    op.create_table(
        'auth_sessions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
        sa.Column('ip', sa.String(length=45), nullable=True),
        sa.Column('revoked', sa.Boolean(), nullable=False, server_default=sa.text('0')),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('token_hash'),
    )
    op.create_index(op.f('ix_auth_sessions_user_id'), 'auth_sessions', ['user_id'], unique=False)

    op.create_table(
        'activity_log',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=True),
        sa.Column('actor_email', sa.String(length=160), nullable=True),
        sa.Column('action', sa.String(length=60), nullable=False),
        sa.Column('category', sa.String(length=30), nullable=False),
        sa.Column('summary', sa.String(length=400), nullable=False),
        sa.Column('entity_type', sa.String(length=30), nullable=True),
        sa.Column('entity_id', sa.Integer(), nullable=True),
        sa.Column('ip', sa.String(length=45), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    for col in ('action', 'category', 'created_at', 'user_id'):
        op.create_index(op.f(f'ix_activity_log_{col}'), 'activity_log', [col], unique=False)

    # Role vocabulary: V2's "user"/"admin" become the LMS roles.
    op.execute("UPDATE users SET role = 'Employee' WHERE role = 'user'")
    op.execute("UPDATE users SET role = 'InnovationAdmin' WHERE role = 'admin'")


def downgrade() -> None:
    op.execute("UPDATE users SET role = 'Employee'")
    op.drop_table('activity_log')   # its indexes go with it
    op.drop_table('auth_sessions')
    op.drop_constraint('fk_users_created_by', 'users', type_='foreignkey')
    for col in ('created_by_id', 'created_at', 'last_login_at', 'locked_until', 'failed_attempts',
                'must_change_password', 'is_active', 'password_hash'):
        op.drop_column('users', col)
