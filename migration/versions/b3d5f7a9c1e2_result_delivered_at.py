"""game_results.result_delivered_at: when the Santa got the result of the draw

Revision ID: b3d5f7a9c1e2
Revises: a2c4e6f8b0d1
Create Date: 2026-12-22

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'b3d5f7a9c1e2'
down_revision: Union[str, None] = 'a2c4e6f8b0d1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('game_results', sa.Column('result_delivered_at', sa.DateTime(timezone=True), nullable=True))
    # the results of the draws made before are taken as delivered: nobody is sent an old result again
    op.execute('UPDATE game_results SET result_delivered_at = coalesce(assigned_at, now())')


def downgrade() -> None:
    op.drop_column('game_results', 'result_delivered_at')
