"""tracking numbers, the log of the administrators, settings, when the contacts were entered

Revision ID: e6a8b0c2d4f5
Revises: d5f7a9b1c3e4
Create Date: 2026-12-24

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'e6a8b0c2d4f5'
down_revision: Union[str, None] = 'd5f7a9b1c3e4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('game_results', sa.Column('tracking', sa.String(length=64), nullable=True))
    op.add_column('users', sa.Column('contacts_updated_at', sa.DateTime(timezone=True), nullable=True))
    # it is not known when they were entered: the days before the deletion count from now
    op.execute('UPDATE users SET contacts_updated_at = now() '
               'WHERE encrypted_address IS NOT NULL OR encrypted_number IS NOT NULL')
    op.create_table(
        'admin_actions',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('admin_id', sa.BigInteger(), nullable=True),
        sa.Column('action', sa.String(length=32), nullable=False),
        sa.Column('target', sa.String(length=256), nullable=True),
        sa.Column('details', sa.String(length=256), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index('ix_admin_actions_created_at', 'admin_actions', ['created_at'])
    op.create_table(
        'settings',
        sa.Column('key', sa.String(length=64), primary_key=True),
        sa.Column('value', sa.String(length=256), nullable=False),
    )


def downgrade() -> None:
    op.drop_table('settings')
    op.drop_index('ix_admin_actions_created_at', table_name='admin_actions')
    op.drop_table('admin_actions')
    op.drop_column('users', 'contacts_updated_at')
    op.drop_column('game_results', 'tracking')
