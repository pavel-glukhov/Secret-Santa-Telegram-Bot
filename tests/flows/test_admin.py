"""/stats and /broadcast: only for TELEGRAM_CHAT_ID and the superusers."""
import asyncio
from datetime import datetime, timedelta

import pytest

from app.bot.communication import broadcast
from app.bot.handlers import admin
from app.core.config.app_config import load_config
from app.core.database.models import GameResult
from app.core.redis import get_redis_client
from app.core.scheduler.operations import TaskScheduler
from tests.factories import get_user, make_room, make_user

ADMIN, SUPER, U1, U2, GONE = 1001, 1002, 2001, 2002, 2003
ROOM, OLD_ROOM = 791266, 791267


def job():
    """A job function the RedisJobStore can store by reference."""


@pytest.fixture(autouse=True)
def admin_chat(monkeypatch):
    monkeypatch.setattr(load_config().bot, "admin_chat_id", str(ADMIN))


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


def _interrupted(queue: list[int], status: str = broadcast.RUNNING, delivered: int = 0) -> None:
    """A broadcast stored in Redis as a restart left it: `queue` still to be sent."""
    redis = get_redis_client()
    redis.hset(broadcast.STATE_KEY, mapping={
        "admin_id": ADMIN, "language": "eng", "text": "Season greetings", "status": status,
        "total": len(queue) + delivered, "delivered": delivered, "blocked": 0, "failed": 0, "started_at": 0})
    if queue:
        redis.rpush(broadcast.QUEUE_KEY, *queue)


async def test_a_broadcast_is_kept_in_redis_until_it_is_over(tg, session, monkeypatch):
    await _users(session)
    seen = []
    send = broadcast.send_message

    async def recording_send(user_id, text, **kwargs):
        seen.append(broadcast.progress())
        return await send(user_id, text, **kwargs)

    monkeypatch.setattr(broadcast, "send_message", recording_send)

    await tg.send(ADMIN, "/broadcast")
    await tg.send(ADMIN, "Hello")
    await tg.click(ADMIN, "admin_broadcast_send")
    await asyncio.gather(*admin.broadcast_tasks)

    assert [(p["total"], p["left"]) for p in seen] == [(4, 4), (4, 3), (4, 2), (4, 1)]
    assert broadcast.progress() is None
    assert not get_redis_client().exists(broadcast.QUEUE_KEY)


async def test_a_broadcast_interrupted_by_a_restart_goes_on(tg, session):
    """SUPER and U1 got it before the restart: only U2 is left."""
    await _users(session)
    _interrupted(queue=[U2], delivered=2)

    assert broadcast.resume_broadcast()
    await asyncio.gather(*admin.broadcast_tasks)

    assert tg.last_text(U2) == "Season greetings"
    assert tg.messages(U1) == [] and tg.messages(SUPER) == []
    texts = [m.text for m in tg.messages(ADMIN)]
    assert any("goes on: 1 of 3" in t for t in texts), texts
    assert "Delivered: 3" in texts[-1]
    assert broadcast.progress() is None


async def test_nothing_to_resume_without_a_stored_broadcast(tg, session):
    assert not broadcast.resume_broadcast()
    assert not admin.broadcast_tasks


async def test_a_second_broadcast_waits_for_the_running_one(tg, session):
    await _users(session)
    _interrupted(queue=[U1, U2], delivered=1)

    await tg.send(ADMIN, "/broadcast")

    assert "already in progress: sent 1 of 3" in tg.last_text(ADMIN)
    assert await tg.state(ADMIN) is None, "no new text is asked"
    assert not broadcast.start_broadcast(ADMIN, "eng", [U1], "Another one")


async def test_the_admin_stops_the_broadcast(tg, session):
    await _users(session)
    _interrupted(queue=[U1, U2], delivered=1)
    await tg.send(ADMIN, "/broadcast")

    await tg.click(ADMIN, broadcast.STOP_CALLBACK)

    assert "Stopping the broadcast" in tg.last_text(ADMIN)
    assert broadcast.progress()["status"] == broadcast.STOPPING
    broadcast.resume_broadcast()
    await asyncio.gather(*admin.broadcast_tasks)
    assert tg.messages(U1) == [] and tg.messages(U2) == []
    report = tg.last_text(ADMIN)
    assert "Delivered: 1" in report and "not sent: 2" in report
    assert broadcast.progress() is None


async def test_stop_when_nothing_runs(tg, session):
    await _users(session)
    _interrupted(queue=[U1])
    await tg.send(ADMIN, "/broadcast")
    get_redis_client().delete(broadcast.STATE_KEY, broadcast.QUEUE_KEY)

    await tg.click(ADMIN, broadcast.STOP_CALLBACK)

    assert tg.last_text(ADMIN) == "No broadcast is in progress."


async def test_a_user_who_blocked_the_bot_meanwhile_is_disabled_on_resume(tg, session):
    await _users(session)
    tg.api.blocked.add(U2)
    _interrupted(queue=[U1, U2])

    broadcast.resume_broadcast()
    await asyncio.gather(*admin.broadcast_tasks)

    assert (await get_user(session, U2)).is_active is False
    assert "Blocked the bot: 1" in tg.last_text(ADMIN)


async def test_a_shutdown_in_the_middle_of_a_send_keeps_the_user_in_the_queue(tg, session, monkeypatch):
    """The bot stops while the message to U1 is on its way: U1 is sent to again after the restart."""
    await _users(session)
    _interrupted(queue=[U1, U2])
    sending = asyncio.Event()

    async def hanging_send(user_id, text, **kwargs):
        sending.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(broadcast, "send_message", hanging_send)
    broadcast.resume_broadcast()
    await sending.wait()

    await broadcast.cancel_broadcast()

    assert not admin.broadcast_tasks
    assert get_redis_client().lrange(broadcast.QUEUE_KEY, 0, -1) == [str(U1), str(U2)]
    assert broadcast.progress()["delivered"] == 0
