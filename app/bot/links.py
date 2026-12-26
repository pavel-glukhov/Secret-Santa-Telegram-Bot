"""Links that open the bot in Telegram, and the invitation they carry."""
import re

from app.bot.validation import parse_room_number
from app.core.config.app_config import load_config

# "<room number>" or, for a room with a PIN, "<room number>_<key>": in links and in callback data
INVITATION = r'[0-9]+(?:_[0-9a-f]{16})?'


def invitation(room_number: int, key: str | None = None) -> str:
    return f'{room_number}_{key}' if key else str(room_number)


def parse_invitation(text: str | None) -> tuple[int | None, str | None]:
    """The room number and the key at the end of a link or of callback data."""
    match = re.search(rf'(?:^|_)({INVITATION})$', text or '')
    if match is None:
        return None, None
    number, _, key = match.group(1).partition('_')
    return parse_room_number(number), key or None


def invitation_url(room_number: int, key: str | None = None) -> str:
    """key: rooms.join_key, the link lets in without the PIN."""
    return f'https://t.me/{load_config().bot.telegram_login}?start=room_{invitation(room_number, key)}'


def group_url(room_number: int) -> str:
    """Telegram asks for a group, adds the bot to it and sends /start group_<number> there."""
    return f'https://t.me/{load_config().bot.telegram_login}?startgroup=group_{room_number}'
