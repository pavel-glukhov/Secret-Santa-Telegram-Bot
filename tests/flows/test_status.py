"""/status: the state of the running bot, for the administrators only."""
from datetime import datetime, timedelta, timezone

from app import __version__
from app.bot import status as bot_status
from app.bot.communication import broadcast
from app.core.database.models import GameResult
from app.core.health import instance_lock
from app.core.redis import get_redis_client
from app.core.scheduler.operations import EXCHANGE, REMINDER, TaskScheduler, room_task_id
from tests.factories import make_room, make_user
from tests.flows.test_admin import ADMIN, U1, U2, _users, admin_chat, job  # noqa: F401 (admin_chat: autouse)

ROOM, OTHER = 791301, 791302


async def test_the_admin_sees_the_state_of_the_bot(tg, session):
    await _users(session)
    room = await make_room(session, owner_id=U1, number=ROOM, members=(U2,), is_closed=True)
    session.add(GameResult(room_id=room.id, sender_id=U2, recipient_id=U1))
    await session.commit()
    soon = datetime.now(timezone.utc) + timedelta(hours=3)
    tasks = TaskScheduler()
    tasks.add_task(job, soon + timedelta(days=1), room_task_id(OTHER))
    tasks.add_task(job, soon, room_task_id(ROOM))
    tasks.add_task(job, soon, room_task_id(ROOM, REMINDER))
    tasks.add_task(job, soon, room_task_id(ROOM, EXCHANGE))
    get_redis_client().set(instance_lock.key, instance_lock.owner)

    await tg.send(ADMIN, "/status")

    text = tg.last_text(ADMIN)
    assert f"version {__version__}" in text
    assert "PostgreSQL ✅ · Redis ✅" in text
    assert f"Instance: ✅ {instance_lock.owner}" in text
    assert "draws 2 · reminders before the draw 1 · gift day 1 · other 0" in text
    first, second = text.index(f"#{ROOM}"), text.index(f"#{OTHER}")
    assert first < second, "the next draws are in order"
    assert f"#{ROOM} · {soon:%Y-%m-%d %H:%M} UTC" in text
    assert "Broadcast: —" in text
    assert "waiting for their result: 1" in text


async def test_another_instance_holding_the_lock_is_shown(tg, session):
    await _users(session)
    get_redis_client().set(instance_lock.key, "other-host:7")

    await tg.send(ADMIN, "/status")

    assert "Instance: ⚠️ other-host:7" in tg.last_text(ADMIN)
    assert "Next draws:\n  —" in tg.last_text(ADMIN)


async def test_a_running_broadcast_is_shown(tg, session):
    await _users(session)
    redis = get_redis_client()
    redis.hset(broadcast.STATE_KEY, mapping={"status": broadcast.RUNNING, "total": 10, "admin_id": ADMIN,
                                             "language": "eng", "text": "hi", "delivered": 3,
                                             "blocked": 0, "failed": 0, "started_at": 0})
    redis.rpush(broadcast.QUEUE_KEY, *range(6))

    await tg.send(ADMIN, "/status")

    assert "Broadcast: 4/10" in tg.last_text(ADMIN)


async def test_status_does_not_exist_for_others(tg, session):
    await _users(session)
    await tg.send(U1, "/status")
    assert not any("PostgreSQL" in m.text for m in tg.messages(U1))


def test_uptime_and_job_kinds():
    assert bot_status.uptime(59) == "0m"
    assert bot_status.uptime(3 * 3600 + 5 * 60) == "3h 05m"
    assert bot_status.uptime(2 * 86400 + 3600 + 60) == "2d 1h 01m"
    assert bot_status.job_kind("123456") == "draw"
    assert bot_status.job_kind("123456-reminder") == "reminder"
    assert bot_status.job_kind("123456-exchange") == "exchange"
    assert bot_status.job_kind("cleanup") == "other"


async def test_a_service_that_does_not_answer_is_shown_down(tg, session, monkeypatch):
    await make_user(session, ADMIN, language="eng")

    async def down():
        raise ConnectionError

    monkeypatch.setattr(bot_status, "check_database", down)
    values = await bot_status.collect(session)
    assert values["database"] == "❌" and values["waiting"] == 0
