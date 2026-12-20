"""room_exclusions, game_results.thanked_at

Revision ID: f6b8d2a4c7e9
Revises: e3f5a7c9b1d4
Create Date: 2026-12-20

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'f6b8d2a4c7e9'
down_revision: Union[str, None] = 'e3f5a7c9b1d4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'room_exclusions',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('room_id', sa.Integer(), sa.ForeignKey('rooms.id', ondelete='CASCADE'), nullable=False),
        sa.Column('first_id', sa.BigInteger(), sa.ForeignKey('users.user_id', ondelete='CASCADE'), nullable=False),
        sa.Column('second_id', sa.BigInteger(), sa.ForeignKey('users.user_id', ondelete='CASCADE'), nullable=False),
        sa.UniqueConstraint('room_id', 'first_id', 'second_id', name='uq_room_exclusions_pair'),
        sa.CheckConstraint('first_id < second_id', name='ck_room_exclusions_ordered'),
    )
    op.create_index('ix_room_exclusions_room_id', 'room_exclusions', ['room_id'])
    op.add_column('game_results', sa.Column('thanked_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('game_results', 'thanked_at')
    op.drop_index('ix_room_exclusions_room_id', table_name='room_exclusions')
    op.drop_table('room_exclusions')
