"""
rooms.draw_at keeps a draw until its results are sent: a draw whose job is
gone (the database was down, the bot crashed, Redis was lost) is found by it.
"""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.exc import OperationalError

from app.bot.communication import users_checker
from app.bot.communication.draw_recovery import JOB_ID, recover_draws, restore_draws
from app.bot.communication.result_mailing import draw_is_running, send_result_of_game
from app.core.database.repo.game_result import GameResultRepo
from app.core.database.repo.rooms import RoomRepo
from app.core.scheduler.operations import REMINDER, TaskScheduler, room_task_id
from tests.factories import game_results, get_room, make_room, make_user

A, B, C = PLAYERS = (1001, 2002, 3003)
ROOM = 790458
TYPED = "%Y-%m-%d %H:%M"


@pytest.fixture
async def room(session):
    for uid in PLAYERS:
        await make_user(session, uid, language="eng", timezone="UTC")
    return await make_room(session, owner_id=A, number=ROOM, name="Family", members=(B, C))


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _plan(tg, days=3) -> datetime:
    """The owner types the draw time."""
    when = (_now() + timedelta(days=days)).replace(second=0, microsecond=0)
    await tg.click(A, f"room_change-game-dt_{ROOM}")
    await tg.send(A, when.strftime(TYPED))
    return when


async def _planned(session) -> datetime | None:
    session.expire_all()
    return (await RoomRepo(session).planned_draws()).get(ROOM)


def _job():
    return TaskScheduler().get_task(ROOM)


async def _until_finished(session, timeout=5.0):
    async with asyncio.timeout(timeout):
        while await _planned(session) is not None or draw_is_running(ROOM):  # noqa: ASYNC110
            await asyncio.sleep(0.05)


async def test_the_draw_time_is_kept_in_the_database_until_the_draw(tg, session, room):
    first = await _plan(tg, days=3)
    assert await _planned(session) == first == _job().next_run_time
    second = await _plan(tg, days=5)
    assert await _planned(session) == second == _job().next_run_time

    await send_result_of_game(room_number=ROOM)
    assert await _planned(session) is None


async def test_the_draws_of_a_lost_redis_are_restored_with_their_reminders(tg, session, room):
    when = await _plan(tg)
    TaskScheduler().remove_room_tasks(ROOM)

    await restore_draws()

    assert _job().next_run_time == when
    assert TaskScheduler().get_task(room_task_id(ROOM, REMINDER)).next_run_time == when - timedelta(days=1)
    assert TaskScheduler().get_task(JOB_ID) is not None


async def test_a_draw_the_database_failed_is_held_by_the_recovery(tg, session, room, running_scheduler, monkeypatch):
    save, failed = GameResultRepo.save_draw, asyncio.Event()

    async def is_down(*args):
        failed.set()
        raise OperationalError("INSERT", {}, Exception("the connection is closed"))

    monkeypatch.setattr(GameResultRepo, "save_draw", is_down)
    await RoomRepo(session).update(ROOM, draw_at=_now())
    TaskScheduler().add_task(send_result_of_game, date_time=_now(), task_id=ROOM, room_number=ROOM)
    running_scheduler.resume()
    await asyncio.wait_for(failed.wait(), 5)
    await asyncio.sleep(0.1)
    assert _job() is None and await game_results(session, ROOM) == []

    monkeypatch.setattr(GameResultRepo, "save_draw", save)
    assert await recover_draws() == 1
    await _until_finished(session)

    assert len(await game_results(session, ROOM)) == 3
    assert all(len(tg.messages(uid)) == 1 for uid in PLAYERS)


async def test_nothing_is_restored_for_a_draw_that_runs_or_has_its_job(tg, session, room, monkeypatch):
    await _plan(tg)
    assert await recover_draws() == 0

    TaskScheduler().remove_room_tasks(ROOM)
    entered, go_on = asyncio.Event(), asyncio.Event()
    save = GameResultRepo.save_draw

    async def slow(*args):
        entered.set()
        await go_on.wait()
        await save(*args)

    monkeypatch.setattr(GameResultRepo, "save_draw", slow)
    draw = asyncio.create_task(send_result_of_game(room_number=ROOM))
    await asyncio.wait_for(entered.wait(), 5)
    assert await recover_draws() == 0
    await send_result_of_game(room_number=ROOM)  # a second run does nothing
    go_on.set()
    await draw

    assert len(await game_results(session, ROOM)) == 3
    assert await recover_draws() == 0


async def test_a_job_stored_by_an_older_version_gets_its_time_in_the_database(tg, session, room):
    when = _now() + timedelta(days=2)
    TaskScheduler().add_task(send_result_of_game, date_time=when, task_id=ROOM, room_number=ROOM)
    await restore_draws()
    assert await _planned(session) == when


async def test_the_time_in_the_database_wins_over_an_old_backup_of_redis(tg, session, room):
    when = await _plan(tg)
    _job().reschedule("date", run_date=when - timedelta(days=2))
    await restore_draws()
    assert _job().next_run_time == when


async def test_a_draw_without_enough_players_is_not_repeated(tg, session, room):
    await _plan(tg)
    tg.api.blocked.update({B, C})
    await send_result_of_game(room_number=ROOM)
    assert (await get_room(session, ROOM)).is_closed and await _planned(session) is None
    assert await recover_draws() == 0


async def test_a_mark_the_database_refused_is_repeated(tg, session, room, monkeypatch):
    """The results are out: the failure of one mark neither stops the others nor sends anything twice."""
    mark, failures = GameResultRepo.mark_delivered, [1]

    async def fails_once(self, room_db_id, sender_ids):
        if failures:
            failures.pop()
            raise OperationalError("UPDATE", {}, Exception("the connection is closed"))
        await mark(self, room_db_id, sender_ids)

    monkeypatch.setattr(GameResultRepo, "mark_delivered", fails_once)
    await send_result_of_game(room_number=ROOM)

    assert all(len(tg.messages(uid)) == 1 for uid in PLAYERS)
    assert await GameResultRepo(session).undelivered_count(ROOM) == 0


async def test_a_failure_of_the_recovery_does_not_stop_the_start(tg, session, room, monkeypatch):
    async def is_down(*args):
        raise OSError("connection refused")

    monkeypatch.setattr(RoomRepo, "planned_draws", is_down)
    await restore_draws()
    assert TaskScheduler().get_task(JOB_ID) is not None, "it is tried again later"


@pytest.mark.parametrize("planned", [True, False], ids=["draw_at", "a job of an older version"])
async def test_a_draw_without_a_connection_to_telegram_waits_for_it(tg, session, room, running_scheduler, monkeypatch,
                                                                    planned):
    """A laptop that wakes up before its network: nobody is unreachable, the room is not closed."""
    async def no_pause(seconds):
        return None

    monkeypatch.setattr(users_checker, "sleep", no_pause)
    if planned:
        await RoomRepo(session).update(ROOM, draw_at=_now())
    tg.api.down = True
    await send_result_of_game(room_number=ROOM)

    assert not (await get_room(session, ROOM)).is_closed
    assert await game_results(session, ROOM) == [] and await _planned(session) is not None

    tg.api.down = False
    assert await recover_draws() == 1
    running_scheduler.resume()
    await _until_finished(session)
    assert len(await game_results(session, ROOM)) == 3
    assert all(len(tg.messages(uid)) == 1 for uid in PLAYERS)
