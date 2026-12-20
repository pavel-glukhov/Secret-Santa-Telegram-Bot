"""A room that is deleted or closed keeps none of its scheduled jobs."""
from datetime import datetime, timedelta

from app.bot.communication.result_mailing import send_result_of_game
from app.core.scheduler.operations import EXCHANGE, REMINDER, TaskScheduler, room_task_id
from tests.factories import get_room, make_room, make_user

OWNER, MEMBER = 1001, 2002
ROOM = 790654


def job():
    """A job function the RedisJobStore can store by reference."""


def _schedule_all():
    later = datetime.now() + timedelta(days=3)
    for kind in (None, REMINDER, EXCHANGE):
        TaskScheduler().add_task(job, later, room_task_id(ROOM, kind))


def _room_jobs():
    return [j.id for j in TaskScheduler().get_all_tasks() if j.id.split('-')[0] == str(ROOM)]


async def test_deleted_room_keeps_no_jobs(tg, session):
    await make_user(session, OWNER, language="eng")
    await make_room(session, owner_id=OWNER, number=ROOM)
    _schedule_all()

    await tg.click(OWNER, f"room_delete_{ROOM}")
    await tg.send(OWNER, "confirm")

    assert await get_room(session, ROOM) is None
    assert _room_jobs() == []


async def test_room_closed_for_lack_of_players_keeps_no_jobs(tg, session):
    for uid in (OWNER, MEMBER):
        await make_user(session, uid, language="eng")
    await make_room(session, owner_id=OWNER, number=ROOM, members=(MEMBER,))
    _schedule_all()

    await send_result_of_game(room_number=ROOM)

    assert (await get_room(session, ROOM)).is_closed
    assert _room_jobs() == []
