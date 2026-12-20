"""rooms.exchange_date: the day the gifts are given

Revision ID: d7a1b9e3c5f2
Revises: c4d2e8f1a6b3
Create Date: 2026-12-20

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'd7a1b9e3c5f2'
down_revision: Union[str, None] = 'c4d2e8f1a6b3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('rooms', sa.Column('exchange_date', sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column('rooms', 'exchange_date')
