"""broadcaster spaces the sends out instead of starting them all at once."""
import asyncio
import time

from app.bot.communication import telegram_messaging

INTERVAL = 0.05


async def test_sends_start_one_interval_apart(monkeypatch):
    started = []

    async def fake_send(user_id, text, **kwargs):
        started.append(time.monotonic())
        await asyncio.sleep(0.2)  # a slow request must not hold back the next send
        return True

    monkeypatch.setattr(telegram_messaging, "safe_send_message", fake_send)
    monkeypatch.setattr(telegram_messaging, "SEND_INTERVAL", INTERVAL, raising=False)

    begin = time.monotonic()
    delivered = await telegram_messaging.broadcaster(
        [{"user_id": uid, "text": "hi"} for uid in range(5)])
    total = time.monotonic() - begin

    assert delivered == 5
    gaps = [later - earlier for earlier, later in zip(started, started[1:])]
    assert all(gap >= INTERVAL * 0.8 for gap in gaps), gaps
    assert total < 5 * 0.2, "the sends overlap: a slow one does not delay the others"


async def test_failed_sends_are_not_counted(monkeypatch):
    async def fake_send(user_id, text, **kwargs):
        return user_id != 2

    monkeypatch.setattr(telegram_messaging, "safe_send_message", fake_send)
    monkeypatch.setattr(telegram_messaging, "SEND_INTERVAL", 0, raising=False)

    assert await telegram_messaging.broadcaster(
        [{"user_id": uid, "text": "hi"} for uid in range(4)]) == 3
