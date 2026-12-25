"""FSM flows on RedisStorage: data must be JSON, flows survive a restart."""
from datetime import date, timedelta

import pytest
from aiogram import Dispatcher
from aiogram.fsm.storage.redis import RedisStorage
from fakeredis import FakeServer
from fakeredis.aioredis import FakeRedis

from app.bot.loader import dp
from app.runtimes.startup import use_redis_storage
from app.core.config.app_config import load_config
from app.core.scheduler.operations import TaskScheduler
from tests.factories import get_user, make_room, make_user, wish_of

OWNER, MEMBER, GUEST, C = 1001, 2002, 3003, 4004
ROOM = 456555


@pytest.fixture
def redis_fsm(tg):
    server = FakeServer()
    original = dp.fsm.storage

    def restart():
        """A new storage on the same Redis server: what the bot sees after a restart."""
        return use_redis_storage(load_config(), dp, storage=RedisStorage(FakeRedis(server=server)))

    restart()
    yield restart
    dp.fsm.storage = original


async def _users(session):
    for uid in (OWNER, MEMBER, GUEST, C):
        await make_user(session, uid, language="eng")


def test_runtime_storage_is_redis():
    dispatcher = Dispatcher()
    storage = use_redis_storage(load_config(), dispatcher)
    assert isinstance(storage, RedisStorage) and dispatcher.storage is storage


async def test_room_flows_on_redis(tg, session, redis_fsm):
    await _users(session)
    await tg.click(OWNER, "menu_new_room")
    for text in ("Family", "100", "Socks"):
        await tg.send(OWNER, text)
    await make_room(session, owner_id=OWNER, number=ROOM, name="Office", members=(MEMBER,))

    await tg.click(GUEST, "menu_join_room")
    await tg.send(GUEST, str(ROOM))
    await tg.send(GUEST, "Tea")
    assert await wish_of(session, GUEST, ROOM) == "Tea"

    await tg.click(GUEST, f"room_change-wish_{ROOM}")
    await tg.send(GUEST, "Book")
    assert await wish_of(session, GUEST, ROOM) == "Book"

    await tg.click(OWNER, f"room_change-name_{ROOM}")
    await tg.send(OWNER, "Office 2")
    assert tg.api.errors == []


async def test_profile_and_game_flows_on_redis(tg, session, redis_fsm):
    await _users(session)
    await make_room(session, owner_id=OWNER, number=ROOM, members=(MEMBER, GUEST))

    await tg.click(OWNER, "profile_edit_name")
    await tg.send(OWNER, "Ivan")
    await tg.send(OWNER, "Petrov")
    await tg.click(OWNER, "change_time_zone")
    await tg.click(OWNER, "selected_letter:K")
    await tg.click(OWNER, "selected_country:KZ")
    await tg.click(OWNER, "selected_timezone:Asia/Almaty")
    user = await get_user(session, OWNER)
    assert (user.first_name, user.timezone) == ("Ivan", "Asia/Almaty")

    await tg.click(OWNER, f"room_change-game-dt_{ROOM}")
    await tg.click(OWNER, f"cal_day_{(date.today() + timedelta(days=2)).isoformat()}")
    await tg.click(OWNER, "cal_time_1800_2100")
    assert TaskScheduler().get_task(ROOM) is not None


async def test_flow_continues_after_restart(tg, session, redis_fsm):
    await _users(session)
    await tg.click(OWNER, "profile_edit_name")
    prompt = tg.last_message(OWNER).message_id

    redis_fsm()  # the bot restarts while the user is typing
    await tg.send(OWNER, "Ivan")
    await tg.send(OWNER, "Petrov")

    assert (await get_user(session, OWNER)).last_name == "Petrov"
    assert tg.last_message(OWNER).message_id == prompt, "the same prompt is edited after the restart"
