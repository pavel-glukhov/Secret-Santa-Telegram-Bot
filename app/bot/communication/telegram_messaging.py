"""
Messages the bot sends on its own: draw results, notifications, reminders,
broadcasts (not the answers to a user's own action).

Telegram allows about 30 messages a second to different users. Every send
goes through one limiter for the whole process, so draws, reminders and a
broadcast running at the same time stay below it together.
"""
import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from aiogram.exceptions import (TelegramAPIError, TelegramBadRequest,
                                TelegramForbiddenError, TelegramNetworkError, TelegramNotFound,
                                TelegramRetryAfter, TelegramServerError,
                                TelegramUnauthorizedError)
from aiohttp import ClientError

from app.bot.loader import bot
from app.core import metrics

logger = logging.getLogger(__name__)

MAX_TEXT_LENGTH = 4096
DELIVERED, BLOCKED, FAILED = 'delivered', 'blocked', 'failed'
SEND_KWARGS = {'reply_markup', 'parse_mode', 'disable_web_page_preview', 'entities'}


class RateLimiter:
    """Sends start at least `interval` seconds apart; a flood limit holds everyone."""

    def __init__(self, interval: float):
        self.interval = interval
        self._next = 0.0
        self._hold_until = 0.0

    async def wait(self) -> None:
        loop = asyncio.get_running_loop()
        slot = self._take_slot(loop.time())
        while True:
            now = loop.time()
            if slot > now:
                await asyncio.sleep(slot - now)
            elif now < self._hold_until:
                # a flood limit came while waiting: queue again after it, still spaced
                slot = self._take_slot(now)
            else:
                return

    def _take_slot(self, now: float) -> float:
        # no await between reading and moving the slot: atomic for asyncio
        slot = max(now, self._next, self._hold_until)
        self._next = slot + self.interval
        return slot

    def hold(self, seconds: float) -> None:
        """After "Too Many Requests" nobody sends for `seconds`."""
        self._hold_until = max(self._hold_until, asyncio.get_running_loop().time() + seconds)


# 20 a second leaves room for the answers to the users' own actions
limiter = RateLimiter(interval=0.05)


async def send_message(user_id: int,
                       text: str,
                       disable_notification: bool = False,
                       max_retries: int = 3,
                       **kwargs) -> str:
    """Send one message; returns DELIVERED, BLOCKED (the user blocked the bot) or FAILED."""
    outcome = await _send(user_id, text, disable_notification, max_retries, **kwargs)
    metrics.MESSAGES.labels(outcome).inc()
    return outcome


async def _send(user_id: int, text: str, disable_notification: bool, max_retries: int, **kwargs) -> str:
    if len(text) > MAX_TEXT_LENGTH:
        logger.error(f"Target [ID:{user_id}]: text too long, {len(text)} characters. "
                     f"Telegram limit is {MAX_TEXT_LENGTH}")
        return FAILED
    send_kwargs = {k: v for k, v in kwargs.items() if k in SEND_KWARGS}

    for attempt in range(max_retries + 1):
        await limiter.wait()
        try:
            await bot.send_message(user_id, text, disable_notification=disable_notification, **send_kwargs)
            logger.debug(f"Message to [ID:{user_id}] has been sent successfully.")
            return DELIVERED

        except TelegramForbiddenError:
            logger.info(f"Target [ID:{user_id}]: blocked by user")
            return BLOCKED

        except TelegramRetryAfter as e:
            logger.warning(f"Target [ID:{user_id}]: too many requests, everyone waits {e.retry_after} s")
            metrics.SEND_RETRIES.labels('flood_limit').inc()
            limiter.hold(e.retry_after)

        # aiogram wraps the errors of the connection and the timeouts in TelegramNetworkError
        except (TelegramServerError, TelegramNetworkError, ClientError) as e:
            logger.warning(f"Target [ID:{user_id}]: {type(e).__name__}, retrying")
            metrics.SEND_RETRIES.labels('connection').inc()
            await asyncio.sleep(min(2 ** attempt, 60))

        except (TelegramBadRequest, TelegramNotFound) as e:
            logger.error(f"Target [ID:{user_id}]: {e.message}")
            return FAILED

        except TelegramUnauthorizedError:
            logger.error(f"Target [ID:{user_id}]: Invalid token or bot deleted")
            return FAILED

        except TelegramAPIError:
            logger.exception(f"Target [ID:{user_id}]: Unknown API error")
            return FAILED

        except Exception:
            logger.exception(f"Target [ID:{user_id}]: Unexpected error")
            return FAILED

    logger.error(f"Target [ID:{user_id}]: retry limit reached")
    return FAILED


async def safe_send_message(user_id: int, text: str, disable_notification: bool = False,
                            max_retries: int = 3, **kwargs) -> bool:
    """send_message for callers that only need to know whether it was delivered."""
    return await send_message(user_id, text, disable_notification, max_retries, **kwargs) == DELIVERED


@dataclass
class SendStats:
    delivered: int = 0
    blocked: int = 0
    failed: int = 0
    blocked_ids: list[int] = field(default_factory=list)
    # blocked or failed
    undelivered_ids: list[int] = field(default_factory=list)

    def add(self, user_id: int, outcome: str) -> None:
        setattr(self, outcome, getattr(self, outcome) + 1)
        if outcome == BLOCKED:
            self.blocked_ids.append(user_id)
        if outcome != DELIVERED:
            self.undelivered_ids.append(user_id)


async def send_many(messages: list[dict],
                    on_delivered: Callable[[int], Awaitable[None]] | None = None) -> SendStats:
    """
    Messages {'user_id', 'text', 'reply_markup'?} sent concurrently, paced by
    the limiter: a slow request does not hold back the next one.
    on_delivered(user_id) is awaited right after each message that arrived.
    """
    stats = SendStats()
    valid = []
    for message in messages:
        if isinstance(message, dict) and 'user_id' in message and 'text' in message:
            valid.append(message)
        else:
            # without the values: the text may hold an address
            logger.error(f"Incorrect message data: {list(message) if isinstance(message, dict) else type(message)}")

    async def send(message: dict) -> str:
        outcome = await send_message(message['user_id'], message['text'], reply_markup=message.get('reply_markup'))
        if outcome == DELIVERED and on_delivered is not None:
            await on_delivered(message['user_id'])
        return outcome

    outcomes = await asyncio.gather(*(send(message) for message in valid))
    for message, outcome in zip(valid, outcomes):
        stats.add(message['user_id'], outcome)
    logger.info(f"Sending statistics: delivered {stats.delivered}, blocked {stats.blocked}, failed {stats.failed}")
    return stats


async def broadcaster(messages: list) -> int:
    """send_many; returns the number of messages delivered."""
    if not messages or not isinstance(messages, list):
        logger.error("Invalid or empty message list")
        return 0
    return (await send_many(messages)).delivered
