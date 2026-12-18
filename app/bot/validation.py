"""
Input limits derived from the database schema, so that the bot rejects
values the columns cannot hold instead of failing on INSERT/UPDATE.
"""
from app.core.database.models import Room, User, WishRoom


def _max_length(table, column: str) -> int:
    return table.__table__.c[column].type.length


ROOM_NAME_MAX_LENGTH = _max_length(Room, 'name')
ROOM_BUDGET_MAX_LENGTH = _max_length(Room, 'budget')
WISH_MAX_LENGTH = _max_length(WishRoom, 'wish')
FIRST_NAME_MAX_LENGTH = _max_length(User, 'first_name')
LAST_NAME_MAX_LENGTH = _max_length(User, 'last_name')
