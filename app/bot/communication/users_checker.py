import asyncio
import logging

from aiogram.exceptions import (TelegramAPIError, TelegramBadRequest,
                                TelegramForbiddenError, TelegramNetworkError,
                                TelegramRetryAfter,
                                TelegramServerError)
from aiohttp import ClientError

from app.bot.loader import bot
from app.core.database.repo.users import UserRepo

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3


async def checking_user_is_active(user_id: int, session) -> bool:
    """
    Whether the bot can write to the user: the user has not blocked it and
    the chat exists. A user who blocked the bot is disabled.

    Flood limits, network errors and errors of Telegram's servers (5xx) are
    temporary: the check is repeated, so that a member does not drop out of
    the draw because of them.
    """
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            await bot.send_chat_action(user_id, action='typing')
            return True

        except TelegramForbiddenError:
            logger.info(f"The bot was blocked by user [ID:{user_id}]")
            await UserRepo(session).disable_user(user_id)
            return False

        except TelegramBadRequest as e:
            logger.warning(f"Target [ID:{user_id}]: checking failed: {e.message}")
            return False

        except TelegramRetryAfter as e:
            logger.warning(f"Target [ID:{user_id}]: flood limit, retry in {e.retry_after} s")
            await asyncio.sleep(e.retry_after)

        except (TelegramServerError, TelegramNetworkError, ClientError) as e:
            logger.warning(f"Target [ID:{user_id}]: {type(e).__name__} (attempt {attempt})")
            await asyncio.sleep(2 ** attempt)

        except TelegramAPIError:
            logger.exception(f"Target [ID:{user_id}]: checking failed")
            return False

    logger.error(f"Target [ID:{user_id}]: not reachable after {MAX_ATTEMPTS} attempts")
    return False
