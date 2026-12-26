"""
Input limits derived from the database schema, so that the bot rejects
values the columns cannot hold instead of failing on INSERT/UPDATE.
"""
import re

from app.core.database.models import GameResult, Room, User, WishRoom


def _max_length(table, column: str) -> int:
    return table.__table__.c[column].type.length


ROOM_NAME_MAX_LENGTH = _max_length(Room, 'name')
ROOM_BUDGET_MAX_LENGTH = _max_length(Room, 'budget')
WISH_MAX_LENGTH = _max_length(WishRoom, 'wish')
FIRST_NAME_MAX_LENGTH = _max_length(User, 'first_name')
LAST_NAME_MAX_LENGTH = _max_length(User, 'last_name')
ADDRESS_MAX_LENGTH = 150  # stored encrypted (LargeBinary): a limit of the bot

# A phone number as people type it: an optional "+", digits, spaces, dashes
# and brackets; 7 to 15 digits (E.164 allows at most 15).
PHONE_RE = re.compile(r'\+?[0-9][0-9 ()\-]*')
PHONE_DIGITS_MIN, PHONE_DIGITS_MAX = 7, 15


def parse_phone_number(text: str | None) -> str | None:
    """The phone number as typed (stripped), None if it is not a phone number."""
    text = (text or '').strip()
    digits = sum(ch in '0123456789' for ch in text)
    if PHONE_RE.fullmatch(text) and PHONE_DIGITS_MIN <= digits <= PHONE_DIGITS_MAX:
        return text
    return None


TRACKING_MAX_LENGTH = _max_length(GameResult, 'tracking')
# letters, digits, spaces and dashes: a link or a note could name the Santa
TRACKING_RE = re.compile(r'(?=.*[0-9])[A-Za-z0-9][A-Za-z0-9 \-]{3,}')


def parse_tracking(text: str | None) -> str | None:
    """The tracking number of a parcel in capitals, None if it is not one."""
    text = ' '.join((text or '').split()).upper()
    return text if len(text) <= TRACKING_MAX_LENGTH and TRACKING_RE.fullmatch(text) else None


# Room numbers have ROOM_NUMBER_LENGTH (5-8) digits. Anything longer than 9
# digits does not fit rooms.number (INTEGER) and fails the query in
# PostgreSQL; str.isdigit() also accepts characters int() rejects ("²").
ROOM_NUMBER_RE = re.compile(r'[0-9]{1,9}')


def parse_room_number(text: str | None) -> int | None:
    """The room number typed or sent by the client, None if it is not one."""
    if text is None:
        return None
    text = text.strip()
    return int(text) if ROOM_NUMBER_RE.fullmatch(text) else None


PIN_RE = re.compile(r'[0-9]{4,8}')


def parse_pin(text: str | None) -> str | None:
    """The PIN of a room: 4 to 8 digits, leading zeros matter; None if it is not one."""
    text = (text or '').strip()
    return text if PIN_RE.fullmatch(text) else None
