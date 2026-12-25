"""group_cards: the invitations posted in groups; rooms.previous_id: the game played before

Revision ID: b9d1e3f5a7c0
Revises: a8c0d2e4f6b9
Create Date: 2026-12-25

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'b9d1e3f5a7c0'
down_revision: Union[str, None] = 'a8c0d2e4f6b9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'group_cards',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('room_id', sa.Integer(), sa.ForeignKey('rooms.id', ondelete='SET NULL'), nullable=True),
        sa.Column('chat_id', sa.BigInteger(), nullable=False),
        sa.Column('message_id', sa.BigInteger(), nullable=False),
        sa.Column('language', sa.String(length=3), nullable=True),
        sa.Column('shown', sa.String(length=64), nullable=False),
        sa.UniqueConstraint('room_id', 'chat_id', name='uq_group_cards_room_chat'),
    )
    op.add_column('rooms', sa.Column('previous_id', sa.Integer(), nullable=True))
    op.create_foreign_key('rooms_previous_id_fkey', 'rooms', 'rooms', ['previous_id'], ['id'], ondelete='SET NULL')


def downgrade() -> None:
    op.drop_constraint('rooms_previous_id_fkey', 'rooms', type_='foreignkey')
    op.drop_column('rooms', 'previous_id')
    op.drop_table('group_cards')
