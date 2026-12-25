"""The draw fired by the scheduler itself: the job stored in Redis runs and mails the results."""
import asyncio
from datetime import datetime, timedelta, timezone

from app.bot.communication.result_mailing import draw_is_running, send_result_of_game
from app.core.scheduler import allow_late_runs
from app.core.scheduler.operations import TaskScheduler
from tests.factories import game_results, make_room, make_user

A, B, C = 1001, 2002, 3003
ROOM = 790456


async def _room(session):
    for uid in (A, B, C):
        await make_user(session, uid, language="eng")
    await make_room(session, owner_id=A, number=ROOM, name="Family", members=(B, C))


async def _wait_for_draw(tg, timeout=5.0):
    """Until every member got the result and the job is over: it writes to the database after the last message."""
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        if all(tg.messages(uid) for uid in (A, B, C)) and not draw_is_running(ROOM):
            return
        await asyncio.sleep(0.1)


async def test_scheduled_draw_runs_at_its_time(tg, session, running_scheduler):
    await _room(session)
    running_scheduler.resume()
    TaskScheduler().add_task(send_result_of_game,
                             date_time=datetime.now(timezone.utc) + timedelta(seconds=1),
                             task_id=ROOM, room_number=ROOM)

    await _wait_for_draw(tg)

    assert len(await game_results(session, ROOM)) == 3
    assert all(len(tg.messages(uid)) == 1 for uid in (A, B, C))
    assert TaskScheduler().get_task(ROOM) is None


async def test_draw_missed_while_the_bot_was_down_runs_on_start(tg, session, running_scheduler):
    """The bot was stopped (deploy, crash) at the draw time: the draw happens when it is back."""
    await _room(session)
    TaskScheduler().add_task(send_result_of_game,
                             date_time=datetime.now(timezone.utc) - timedelta(minutes=10),
                             task_id=ROOM, room_number=ROOM)

    running_scheduler.resume()
    await _wait_for_draw(tg)

    assert len(await game_results(session, ROOM)) == 3
    assert all(len(tg.messages(uid)) == 1 for uid in (A, B, C))


async def test_missed_draw_stored_by_an_older_version_runs_on_start(tg, session, running_scheduler):
    """Jobs already in Redis were stored with APScheduler's 1 second grace time."""
    await _room(session)
    running_scheduler.add_job(send_result_of_game, 'date',
                              run_date=datetime.now(timezone.utc) - timedelta(minutes=10),
                              kwargs={'room_number': ROOM}, id=str(ROOM), misfire_grace_time=1)

    allow_late_runs()
    running_scheduler.resume()
    await _wait_for_draw(tg)

    assert len(await game_results(session, ROOM)) == 3
