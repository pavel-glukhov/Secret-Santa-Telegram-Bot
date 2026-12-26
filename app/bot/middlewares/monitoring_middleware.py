import time
from typing import Any
from collections.abc import Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import Update

from app.core import metrics
from app.core.logs import new_context


class MonitoringMiddleware(BaseMiddleware):
    """The records of the log written during an update carry its id and its user; its duration is measured."""

    async def __call__(
        self,
        handler: Callable[[Update, dict[str, Any]], Awaitable[Any]],
        event: Update,
        data: dict[str, Any],
    ) -> Any:
        user = data.get('event_from_user')
        new_context(update_id=event.update_id, user_id=user.id if user else None)
        started = time.perf_counter()
        try:
            return await handler(event, data)
        finally:
            metrics.UPDATE_SECONDS.labels(event.event_type).observe(time.perf_counter() - started)
