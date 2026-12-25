import logging
from asyncio import sleep

from aiogram.exceptions import (TelegramAPIError, TelegramBadRequest,
                                TelegramForbiddenError, TelegramNetworkError,
                                TelegramRetryAfter,
                                TelegramServerError)
from aiohttp import ClientError

from app.bot.loader import bot
from app.core.database.repo.users import UserRepo

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
# seconds getMe may take
PING_TIMEOUT = 10


class TelegramUnavailable(Exception):
    """Telegram does not answer at all: nothing is known about the user."""


async def checking_user_is_active(user_id: int, session) -> bool:
    """
    Whether the bot can write to the user: the user has not blocked it and
    the chat exists. A user who blocked the bot is disabled.

    Flood limits, network errors and errors of Telegram's servers (5xx) are
    temporary: the check is repeated, so that a member does not drop out of
    the draw because of them. Raises TelegramUnavailable when there is no
    connection to Telegram.
    """
    for attempt in range(1, MAX_ATTEMPTS + 1):
        # the last attempt is about the user only: Telegram itself answers
        if attempt == MAX_ATTEMPTS:
            await _require_telegram()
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
            await sleep(e.retry_after)

        except (TelegramServerError, TelegramNetworkError, ClientError) as e:
            logger.warning(f"Target [ID:{user_id}]: {type(e).__name__} (attempt {attempt})")
            await sleep(2 ** attempt)

        except TelegramAPIError:
            logger.exception(f"Target [ID:{user_id}]: checking failed")
            return False

    # the connection may have been lost just now
    await _require_telegram()
    logger.error(f"Target [ID:{user_id}]: not reachable after {MAX_ATTEMPTS} attempts")
    return False


async def _require_telegram() -> None:
    try:
        await bot.get_me(request_timeout=PING_TIMEOUT)
    except TelegramRetryAfter:
        return  # it answers
    except (TelegramAPIError, ClientError) as e:
        raise TelegramUnavailable(f"{type(e).__name__}: {e}") from e
