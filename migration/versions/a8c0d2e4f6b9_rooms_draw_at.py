"""rooms.draw_at: when the draw is due, until its results are sent

The draws scheduled before are in Redis only: the bot fills the column for
them when it starts.

Revision ID: a8c0d2e4f6b9
Revises: f7b9c1d3e5a6
Create Date: 2026-12-25

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'a8c0d2e4f6b9'
down_revision: Union[str, None] = 'f7b9c1d3e5a6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('rooms', sa.Column('draw_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('rooms', 'draw_at')
