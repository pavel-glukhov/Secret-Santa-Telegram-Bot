"""Administrators: the TELEGRAM_CHAT_ID user and the superusers."""
from aiogram import types
from aiogram.filters import Filter
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config.app_config import load_config
from app.core.database.models import User


async def is_admin(session: AsyncSession, user_id: int) -> bool:
    admin_chat_id = load_config().bot.admin_chat_id
    if admin_chat_id and admin_chat_id.strip() == str(user_id):
        return True
    user = await session.get(User, user_id)
    return bool(user and user.is_superuser)


class IsAdmin(Filter):
    async def __call__(self, event: types.TelegramObject, session: AsyncSession,
                       event_from_user: types.User | None = None) -> bool:
        return event_from_user is not None and await is_admin(session, event_from_user.id)
