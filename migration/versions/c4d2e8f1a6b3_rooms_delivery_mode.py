"""rooms.delivery_mode: gifts sent by post or handed over in person

Existing rooms keep sending gifts by post.

Revision ID: c4d2e8f1a6b3
Revises: 3b7c1f2a9d40
Create Date: 2026-12-20

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'c4d2e8f1a6b3'
down_revision: Union[str, None] = '3b7c1f2a9d40'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('rooms', sa.Column('delivery_mode', sa.String(length=16),
                                     nullable=False, server_default='mail'))


def downgrade() -> None:
    op.drop_column('rooms', 'delivery_mode')
