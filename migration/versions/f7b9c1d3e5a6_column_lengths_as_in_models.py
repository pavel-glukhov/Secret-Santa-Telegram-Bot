"""the lengths of the oldest columns as in the models

The first migration made four columns wider than the models say; the bot has
always checked the limits of the models. Nothing is cut: if a value is longer
all the same, the migration stops and says where.

Revision ID: f7b9c1d3e5a6
Revises: e6a8b0c2d4f5
Create Date: 2026-12-24

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import context, op

revision: str = 'f7b9c1d3e5a6'
down_revision: Union[str, None] = 'e6a8b0c2d4f5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# table, column, the length before, the length of the model
COLUMNS = (
    ('rooms', 'name', 64, 16),
    ('users', 'username', 512, 256),
    ('users', 'email', 128, 64),
    ('wishes_rooms', 'wish', 4096, 256),
)


def upgrade() -> None:
    if not context.is_offline_mode():
        too_long = []
        for table, column, _, length in COLUMNS:
            count = op.get_bind().execute(
                sa.text(f'SELECT count(*) FROM {table} WHERE length({column}) > {length}')).scalar_one()
            if count:
                too_long.append(f'{table}.{column}: {count} values longer than {length}')
        if too_long:
            raise RuntimeError('Shorten these values by hand, then upgrade again: ' + '; '.join(too_long))
    for table, column, before, length in COLUMNS:
        op.alter_column(table, column, existing_type=sa.String(length=before), type_=sa.String(length=length))


def downgrade() -> None:
    for table, column, before, length in COLUMNS:
        op.alter_column(table, column, existing_type=sa.String(length=length), type_=sa.String(length=before))
