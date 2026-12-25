"""One send limiter for the whole bot: concurrent sends together stay below the rate."""
import asyncio
import time

from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter

from app.bot.communication import telegram_messaging
from app.bot.communication.telegram_messaging import RateLimiter, broadcaster, send_many

INTERVAL = 0.05


def _fake_bot(monkeypatch, started, behaviour=None):
    async def send_message(user_id, text, **kwargs):
        started.append((time.monotonic(), user_id))
        if behaviour:
            await behaviour(user_id)
        return True

    monkeypatch.setattr(telegram_messaging.bot, "send_message", send_message)


def _paced(monkeypatch):
    monkeypatch.setattr(telegram_messaging, "limiter", RateLimiter(INTERVAL))


# the clock and asyncio wake-ups are this coarse on Windows (15.6 ms)
TICK = 0.02


def _not_paced(started):
    """
    Sends that started too early: the k-th one must start at least k intervals
    after the first. A send woken late may come close to the next one, which
    keeps its slot, so the gap between two neighbours is not the measure.
    """
    times = sorted(t for t, _ in started)
    return [(k, round(times[k] - times[0], 3)) for k in range(1, len(times))
            if times[k] - times[0] < k * INTERVAL - TICK]


async def test_sends_start_one_interval_apart(monkeypatch):
    started = []

    async def slow(user_id):
        await asyncio.sleep(0.2)  # a slow request must not hold back the next send

    _fake_bot(monkeypatch, started, slow)
    _paced(monkeypatch)

    begin = time.monotonic()
    delivered = await broadcaster([{"user_id": uid, "text": "hi"} for uid in range(5)])

    assert delivered == 5
    assert not _not_paced(started)
    assert time.monotonic() - begin < 5 * 0.2, "the sends overlap"


async def test_concurrent_mailings_share_the_rate(monkeypatch):
    started = []
    _fake_bot(monkeypatch, started)
    _paced(monkeypatch)

    await asyncio.gather(
        broadcaster([{"user_id": uid, "text": "draw"} for uid in range(4)]),
        broadcaster([{"user_id": uid, "text": "reminder"} for uid in range(100, 104)]),
        telegram_messaging.safe_send_message(999, "notice"),
    )

    assert len(started) == 9
    assert not _not_paced(started)


async def test_a_flood_limit_holds_every_send(monkeypatch):
    started = []
    flooded = []

    async def flood_once(user_id):
        if user_id == 0 and not flooded:
            flooded.append(True)
            raise TelegramRetryAfter(method=None, message="Too Many Requests", retry_after=1)

    _fake_bot(monkeypatch, started, flood_once)
    _paced(monkeypatch)

    begin = time.monotonic()
    stats = await send_many([{"user_id": uid, "text": "hi"} for uid in range(3)])

    assert stats.delivered == 3
    after_flood = started[1:]
    assert len(after_flood) == 3, "the flooded send is retried"
    assert all(t - begin >= 1 for t, _ in after_flood), "nobody sends during the flood limit"
    assert not _not_paced(after_flood), "and the sends stay spaced after it"


async def test_blocked_and_failed_are_counted(monkeypatch):
    async def outcome(user_id):
        if user_id == 1:
            raise TelegramForbiddenError(method=None, message="Forbidden: bot was blocked by the user")
        if user_id == 2:
            raise ValueError("unexpected")

    _fake_bot(monkeypatch, [], outcome)

    stats = await send_many([{"user_id": uid, "text": "hi"} for uid in range(4)])

    assert (stats.delivered, stats.blocked, stats.failed) == (2, 1, 1)
    assert stats.blocked_ids == [1]


async def test_a_broken_connection_is_retried(monkeypatch):
    """aiogram raises its own TelegramNetworkError, not aiohttp's ClientError."""
    from unittest.mock import AsyncMock

    from aiogram.exceptions import TelegramNetworkError

    from app.bot.communication import telegram_messaging

    send = AsyncMock(side_effect=[TelegramNetworkError(method=None, message="ServerDisconnectedError"), True])
    monkeypatch.setattr(telegram_messaging.bot, "send_message", send)
    monkeypatch.setattr(telegram_messaging.asyncio, "sleep", AsyncMock())

    assert await telegram_messaging.send_message(42, "hello") == telegram_messaging.DELIVERED
    assert send.await_count == 2
