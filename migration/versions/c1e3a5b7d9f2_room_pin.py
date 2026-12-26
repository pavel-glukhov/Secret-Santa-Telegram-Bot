"""rooms.encrypted_pin, rooms.join_key: a room that is entered with a PIN or a private link

Revision ID: c1e3a5b7d9f2
Revises: b9d1e3f5a7c0
Create Date: 2026-12-26

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'c1e3a5b7d9f2'
down_revision: Union[str, None] = 'b9d1e3f5a7c0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('rooms', sa.Column('encrypted_pin', sa.LargeBinary(), nullable=True))
    op.add_column('rooms', sa.Column('join_key', sa.String(length=16), nullable=True))


def downgrade() -> None:
    op.drop_column('rooms', 'join_key')
    op.drop_column('rooms', 'encrypted_pin')
