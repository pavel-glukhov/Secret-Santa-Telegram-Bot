"""game_results: ON DELETE SET NULL for the user foreign keys

Every other foreign key to users has an ON DELETE rule; without one a user
who took part in a draw could not be deleted by the database itself.

Revision ID: 3b7c1f2a9d40
Revises: fe360ae85c8b
Create Date: 2026-12-19

"""
from typing import Sequence, Union

from alembic import op

revision: str = '3b7c1f2a9d40'
down_revision: Union[str, None] = 'fe360ae85c8b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# names PostgreSQL gave to the unnamed constraints of the initial revision
FOREIGN_KEYS = {
    'recipient_id': 'game_results_recipient_id_fkey',
    'sender_id': 'game_results_sender_id_fkey',
}


def _recreate(ondelete: str | None) -> None:
    for column, name in FOREIGN_KEYS.items():
        op.drop_constraint(name, 'game_results', type_='foreignkey')
        op.create_foreign_key(name, 'game_results', 'users',
                              [column], ['user_id'], ondelete=ondelete)


def upgrade() -> None:
    _recreate('SET NULL')


def downgrade() -> None:
    _recreate(None)
