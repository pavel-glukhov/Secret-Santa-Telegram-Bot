"""A message of the administrator to every active user, at most ~20 per second."""
import asyncio
import logging

from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError, TelegramRetryAfter
from aiohttp import ClientError

from app.bot.loader import bot
from app.core.database.repo.users import UserRepo
from app.core.database.sessions import get_session

logger = logging.getLogger(__name__)

# Telegram allows about 30 messages a second to different users; 20 leaves room for the bot's own traffic
SEND_INTERVAL = 0.05
MAX_ATTEMPTS = 3
DELIVERED, BLOCKED, FAILED = 'delivered', 'blocked', 'failed'


async def send_broadcast(user_ids: list[int], text: str) -> dict[str, int]:
    """
    Send text (HTML) to the users one by one. The users who blocked the bot
    are disabled. Returns the counts of delivered, blocked and failed.
    """
    stats = {DELIVERED: 0, BLOCKED: 0, FAILED: 0}
    blocked = []
    for user_id in user_ids:
        outcome = await _send(user_id, text)
        stats[outcome] += 1
        if outcome == BLOCKED:
            blocked.append(user_id)
        await asyncio.sleep(SEND_INTERVAL)

    if blocked:
        async with get_session() as session:
            users = UserRepo(session)
            for user_id in blocked:
                await users.disable_user(user_id)
    logger.info(f'Broadcast finished: {stats}')
    return stats


async def _send(user_id: int, text: str) -> str:
    for _ in range(MAX_ATTEMPTS):
        try:
            await bot.send_message(user_id, text)
            return DELIVERED
        except TelegramRetryAfter as e:
            logger.warning(f'Broadcast: flood limit, waiting {e.retry_after} s')
            await asyncio.sleep(e.retry_after)
        except TelegramForbiddenError:
            return BLOCKED
        except (TelegramAPIError, ClientError) as e:
            logger.warning(f'Broadcast to [ID:{user_id}] failed: {e}')
            return FAILED
    return FAILED
