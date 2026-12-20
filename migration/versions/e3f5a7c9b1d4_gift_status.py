"""gift status: game_results.sent_at / received_at, rooms.revealed_at

Revision ID: e3f5a7c9b1d4
Revises: d7a1b9e3c5f2
Create Date: 2026-12-20

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'e3f5a7c9b1d4'
down_revision: Union[str, None] = 'd7a1b9e3c5f2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('game_results', sa.Column('sent_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('game_results', sa.Column('received_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('rooms', sa.Column('revealed_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('rooms', 'revealed_at')
    op.drop_column('game_results', 'received_at')
    op.drop_column('game_results', 'sent_at')
