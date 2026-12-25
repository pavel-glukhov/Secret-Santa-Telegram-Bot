"""Links that open the bot in Telegram."""
from app.core.config.app_config import load_config


def invitation_url(room_number: int) -> str:
    return f'https://t.me/{load_config().bot.telegram_login}?start=room_{room_number}'


def group_url(room_number: int) -> str:
    """Telegram asks for a group, adds the bot to it and sends /start group_<number> there."""
    return f'https://t.me/{load_config().bot.telegram_login}?startgroup=group_{room_number}'
