from typing import Callable, Generator

from aiogram import BaseMiddleware
from aiogram.types import Update
from sqlalchemy.orm import scoped_session

from app.bot.languages.loader import (language_return_dataclass,
                                      resolve_language)
from app.core.database.repo.users import UserRepo


class LanguageMiddleware(BaseMiddleware):
    """
    Middleware for handling user language.

    Arguments:
    redis_client -- Redis client for interacting with the Redis database.
    session_factory -- SQLAlchemy session factory for database interactions.

    Methods:
    __call__(handler, event, data) -- main method called on each event.
    _get_chat_id(event) -- helper method to get chat_id from the event.
    """

    def __init__(self, redis_client, session_factory: Callable[[
    ], Generator[scoped_session, None, None]]):
        super().__init__()
        self.redis_client = redis_client
        self.session_factory = session_factory

    async def __call__(self, handler, event: Update, data: dict):

        available_languages = self.redis_client().lrange("list_languages", 0, -1)
        chat_id = self._get_chat_id(event)

        async with self.session_factory() as session:
            if chat_id is not None:
                data['available_languages'] = available_languages
                from_user = data.get('event_from_user')
                users = UserRepo(session)
                user = await users.get_user_or_none(chat_id)
                if user is not None and from_user is not None and from_user.username \
                        and user.username != from_user.username:
                    # a changed Telegram username, needed to find the user by it (owner transfer);
                    # an update without a username does not clear the stored one
                    await users.sync_username(user.user_id, from_user.username)
                user_language = user.language if user else None
                if not user_language:
                    user_language = resolve_language(
                        from_user.language_code if from_user else None
                    )
                data['lang'] = await language_return_dataclass(self.redis_client(), user_language)

            return await handler(event, data)

    def _get_chat_id(self, event: Update):
        if event.message and event.message.chat:
            return event.message.chat.id
        elif event.callback_query and event.callback_query.from_user:
            return event.callback_query.from_user.id
        return None
