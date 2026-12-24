from typing import Any
from collections.abc import Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery

from app.bot.filters.rooms import parse_room_number


class RoomNumberMiddleware(BaseMiddleware):
    """Passes the room number of callback data (``..._<number>``) as room_number."""

    async def __call__(
        self,
        handler: Callable[[CallbackQuery, dict[str, Any]], Awaitable[Any]],
        event: CallbackQuery,
        data: dict[str, Any]
    ) -> Any:
        data["room_number"] = parse_room_number(event.data)
        return await handler(event, data)
