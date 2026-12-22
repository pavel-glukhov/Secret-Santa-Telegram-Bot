"""rooms.owner_plays: the owner may organize the room without taking part in the draw

Revision ID: a2c4e6f8b0d1
Revises: f6b8d2a4c7e9
Create Date: 2026-12-22

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'a2c4e6f8b0d1'
down_revision: Union[str, None] = 'f6b8d2a4c7e9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('rooms', sa.Column('owner_plays', sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade() -> None:
    op.drop_column('rooms', 'owner_plays')
