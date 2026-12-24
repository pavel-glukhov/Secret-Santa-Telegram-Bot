from collections.abc import Callable

from aiogram import BaseMiddleware
from aiogram.types import Update
from redis import Redis

from app.bot.languages.loader import (get_available_languages,
                                      language_return_dataclass,
                                      resolve_language)
from app.core.database.repo.users import UserRepo


class LanguageMiddleware(BaseMiddleware):
    """
    Puts the user's translation (data['lang']) and the available languages
    into the handler data; keeps the stored Telegram username up to date.

    Runs after DatabaseMiddleware and uses its session (data['session']);
    session_factory is used only when there is none.
    """

    def __init__(self, redis_client: Callable[[], Redis], session_factory):
        super().__init__()
        self.redis_client = redis_client
        self.session_factory = session_factory

    async def __call__(self, handler, event: Update, data: dict):
        chat_id = self._get_chat_id(event)
        if chat_id is None:
            return await handler(event, data)

        if 'session' in data:
            await self._set_language(chat_id, data, data['session'])
        else:
            async with self.session_factory() as session:
                await self._set_language(chat_id, data, session)
        return await handler(event, data)

    async def _set_language(self, chat_id: int, data: dict, session) -> None:
        data['available_languages'] = get_available_languages(self.redis_client())
        from_user = data.get('event_from_user')
        users = UserRepo(session)
        user = await users.get_user_or_none(chat_id)
        if user is not None and from_user is not None and from_user.username \
                and user.username != from_user.username:
            # a changed Telegram username, needed to find the user by it (owner transfer);
            # an update without a username does not clear the stored one
            await users.sync_username(user.user_id, from_user.username)

        user_language = (user.language if user else None) or resolve_language(
            from_user.language_code if from_user else None)
        data['lang'] = await language_return_dataclass(self.redis_client(), user_language)

    @staticmethod
    def _get_chat_id(event: Update) -> int | None:
        if event.message and event.message.chat:
            return event.message.chat.id
        if event.callback_query and event.callback_query.from_user:
            return event.callback_query.from_user.id
        if event.pre_checkout_query:
            return event.pre_checkout_query.from_user.id
        return None
