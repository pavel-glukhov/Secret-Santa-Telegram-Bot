import logging
from contextlib import suppress
from typing import Any
from collections.abc import Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Update

from app.bot.filters.admin import is_admin
from app.bot.formatting import format_html
from app.core.config.app_config import load_config
from app.core.database.models import User

logger = logging.getLogger(__name__)


class BanMiddleware(BaseMiddleware):
    """
    A user blocked by an administrator (users.banned_at) only gets told so.
    Two things still work: a payment already made is stored, and /paysupport
    answers. Runs after LanguageMiddleware and uses its translation.
    """

    async def __call__(
        self,
        handler: Callable[[Update, dict[str, Any]], Awaitable[Any]],
        event: Update,
        data: dict[str, Any],
    ) -> Any:
        from_user, session = data.get('event_from_user'), data.get('session')
        user = await session.get(User, from_user.id) if from_user and session else None
        if user is None or user.banned_at is None or self._allowed(event) or await is_admin(session, user.user_id):
            return await handler(event, data)

        logger.info(f'The update of [ID:{user.user_id}] was refused: the user is blocked by an administrator')
        text = format_html(data['lang'].messages.admin.user_banned, support_account=load_config().support_account)
        with suppress(TelegramAPIError):
            if event.message:
                await event.message.answer(text=text)
            elif event.callback_query:
                await event.callback_query.answer(text=text, show_alert=True)
            elif event.pre_checkout_query:
                await event.pre_checkout_query.answer(ok=False, error_message=text)
        return None

    @staticmethod
    def _allowed(event: Update) -> bool:
        message = event.message
        return bool(message and (message.successful_payment
                                 or (message.text or '').split('@')[0].strip() == '/paysupport'))
