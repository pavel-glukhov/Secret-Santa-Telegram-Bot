"""
Guessing room numbers and PINs: after a few mistakes a user cannot try again
until the pause is over. One count for all rooms and every way in (the menu,
a link, a button); the administrator sets the limit and the pause in the panel.
"""
import asyncio
import logging
import math

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.repo.settings import (JOIN_ATTEMPTS, JOIN_ATTEMPTS_DEFAULT, JOIN_PAUSE, JOIN_PAUSE_DEFAULT,
                                             SettingsRepo)
from app.core.redis import get_redis_client

logger = logging.getLogger(__name__)

KEY = 'santa:join-attempts:{}'


class JoinAttempts:
    def __init__(self, session: AsyncSession, user_id: int):
        self._settings = SettingsRepo(session)
        self._user_id = user_id
        self._key = KEY.format(user_id)

    async def take(self) -> bool:
        """
        Use one attempt; False: none is left. It is taken before the check
        and given back when it was right, so that many messages sent at once
        do not get past the limit.
        """
        limit = await self._limit()
        used = await asyncio.to_thread(lambda: get_redis_client().incr(self._key))
        if used > limit:
            return False
        await self._start_pause()
        if used == limit:
            logger.warning(f'[ID:{self._user_id}] has used the last attempt to enter a room')
        return True

    async def give_back(self) -> None:
        # the mistakes made before still count: a room of one's own must not reset them
        await asyncio.to_thread(lambda: get_redis_client().decr(self._key))

    async def left(self) -> int:
        used = await asyncio.to_thread(lambda: get_redis_client().get(self._key))
        return max(await self._limit() - int(used or 0), 0)

    async def pause_left(self) -> int:
        """The minutes until the next attempt, 0 when there are attempts left."""
        if await self.left():
            return 0
        seconds = await asyncio.to_thread(lambda: get_redis_client().ttl(self._key))
        if seconds < 0:
            # no expiry: the bot was stopped between the two commands
            await self._start_pause()
            seconds = await self._pause() * 60
        return max(math.ceil(seconds / 60), 1)

    async def _start_pause(self) -> None:
        seconds = await self._pause() * 60
        await asyncio.to_thread(lambda: get_redis_client().expire(self._key, seconds))

    async def _limit(self) -> int:
        return await self._settings.get_int(JOIN_ATTEMPTS, JOIN_ATTEMPTS_DEFAULT)

    async def _pause(self) -> int:
        return await self._settings.get_int(JOIN_PAUSE, JOIN_PAUSE_DEFAULT)
