from contextlib import suppress
from typing import Any
from collections.abc import Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Chat, Update


class PrivateChatsMiddleware(BaseMiddleware):
    """
    The bot works only in private chats: in a group its menus would show a
    member's rooms to everybody. Updates from groups and channels are dropped
    before they reach the database; a button pressed there is answered, so
    that the client stops waiting.
    """

    async def __call__(
        self,
        handler: Callable[[Update, dict[str, Any]], Awaitable[Any]],
        event: Update,
        data: dict[str, Any],
    ) -> Any:
        chat: Chat | None = data.get("event_chat")
        if chat is None or chat.type == ChatType.PRIVATE:
            return await handler(event, data)
        if event.callback_query:
            with suppress(TelegramAPIError):
                await event.callback_query.answer()
        return None
