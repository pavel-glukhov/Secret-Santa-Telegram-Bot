"""/stats and /broadcast: only for TELEGRAM_CHAT_ID and the superusers."""
import asyncio
from datetime import datetime, timedelta

import pytest

from app.bot.communication import broadcast
from app.bot.handlers import admin
from app.core.config.app_config import load_config
from app.core.database.models import GameResult
from app.core.scheduler.operations import TaskScheduler
from tests.factories import get_user, make_room, make_user

ADMIN, SUPER, U1, U2, GONE = 1001, 1002, 2001, 2002, 2003
ROOM, OLD_ROOM = 791266, 791267


def job():
    """A job function the RedisJobStore can store by reference."""


@pytest.fixture(autouse=True)
def admin_chat(monkeypatch):
    monkeypatch.setattr(load_config().bot, "admin_chat_id", str(ADMIN))
    monkeypatch.setattr(broadcast, "SEND_INTERVAL", 0)


async def _users(session):
    await make_user(session, ADMIN, language="eng")
    await make_user(session, SUPER, language="eng", is_superuser=True)
    await make_user(session, U1, language="eng")
    await make_user(session, U2, language="ru")
    await make_user(session, GONE, language="eng", is_active=False)


async def _broadcast(tg, text):
    await tg.send(ADMIN, "/broadcast")
    await tg.send(ADMIN, text)
    await tg.click(ADMIN, "admin_broadcast_send")
    await asyncio.gather(*admin.broadcast_tasks)


async def test_stats_for_the_admin(tg, session):
    await _users(session)
    await make_room(session, owner_id=U1, number=ROOM, members=(U2,))
    old = await make_room(session, owner_id=U1, number=OLD_ROOM, members=(U2, ADMIN), is_closed=True)
    for santa, recipient, sent in ((U1, U2, True), (U2, ADMIN, True), (ADMIN, U1, False)):
        session.add(GameResult(room_id=old.id, sender_id=santa, recipient_id=recipient,
                               sent_at=datetime.now() if sent else None))
    await session.commit()
    TaskScheduler().add_task(job, datetime.now() + timedelta(days=2), str(ROOM))

    await tg.send(ADMIN, "/stats")

    text = tg.last_text(ADMIN)
    assert "Users: <b>5</b> · active 4" in text
    assert "Rooms: <b>2</b> · open 1 · with a draw 1" in text
    assert "Draws scheduled: <b>1</b>" in text
    assert "Players in draws: <b>3</b> · gifts sent 2 · received 0" in text


async def test_stats_for_a_superuser(tg, session):
    await _users(session)

    await tg.send(SUPER, "/stats")

    assert "Statistics" in tg.last_text(SUPER)


async def test_the_commands_do_not_exist_for_others(tg, session):
    await _users(session)

    await tg.send(U1, "/stats")
    await tg.send(U1, "/broadcast")

    assert not any("Statistics" in m.text or "Broadcast" in m.text for m in tg.messages(U1))
    assert await tg.state(U1) is None


async def test_broadcast_reaches_every_active_user(tg, session):
    await _users(session)

    await tg.send(ADMIN, "/broadcast")
    await tg.send(ADMIN, "New season & new rooms!")
    assert "New season &amp; new rooms!" in [m.text for m in tg.messages(ADMIN)], "a preview first"
    assert "active users (4)" in tg.last_text(ADMIN)
    assert tg.messages(U1) == [], "nothing is sent before the confirmation"

    await tg.click(ADMIN, "admin_broadcast_send")
    await asyncio.gather(*admin.broadcast_tasks)

    for uid in (SUPER, U1, U2):
        assert tg.last_text(uid) == "New season &amp; new rooms!"
    assert tg.messages(GONE) == []
    assert "Delivered: 4" in tg.last_text(ADMIN)


async def test_users_who_blocked_the_bot_are_disabled(tg, session):
    await _users(session)
    tg.api.blocked.add(U2)

    await _broadcast(tg, "Hello")

    assert (await get_user(session, U2)).is_active is False
    report = tg.last_text(ADMIN)
    assert "Delivered: 3" in report and "Blocked the bot: 1" in report


async def test_cancelled_broadcast_sends_nothing(tg, session):
    await _users(session)

    await tg.send(ADMIN, "/broadcast")
    await tg.send(ADMIN, "Hello")
    await tg.click(ADMIN, "cancel")
    await tg.click(ADMIN, "admin_broadcast_send")
    await asyncio.gather(*admin.broadcast_tasks)

    assert tg.messages(U1) == []


async def test_a_too_long_text_is_asked_again(tg, session):
    await _users(session)

    await tg.send(ADMIN, "/broadcast")
    await tg.send(ADMIN, "<" * 1100)

    assert "too long" in tg.last_text(ADMIN)
    assert await tg.state(ADMIN) == admin.Broadcast.waiting_text.state
