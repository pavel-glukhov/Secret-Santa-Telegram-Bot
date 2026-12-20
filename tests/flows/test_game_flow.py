"""Scheduling the draw: finished rooms stay finished, forged buttons, menus."""
from datetime import date, timedelta

from sqlalchemy import insert

from app.core.database.models import GameResult
from app.core.scheduler.operations import TaskScheduler
from tests.factories import game_results, get_room, make_room, make_user

OWNER, U2, U3 = 1001, 2002, 3003
ROOM = 789345
TOMORROW = (date.today() + timedelta(days=1)).isoformat()


async def _room(session, **fields):
    for uid in (OWNER, U2, U3):
        await make_user(session, uid, language="eng")
    return await make_room(session, owner_id=OWNER, number=ROOM, name="Family",
                           members=(U2, U3), **fields)


async def _draw_results(session, room):
    for sender, recipient in ((OWNER, U2), (U2, U3), (U3, OWNER)):
        await session.execute(insert(GameResult).values(room_id=room.id, sender_id=sender, recipient_id=recipient))
    room.is_closed = True
    await session.commit()


async def test_finished_room_is_not_scheduled_again(tg, session):
    room = await _room(session)
    await _draw_results(session, room)

    await tg.click(OWNER, f"room_start-game_{ROOM}")
    assert f"room_change-game-dt_{ROOM}" not in tg.callback_data(OWNER)
    await tg.click(OWNER, f"room_change-game-dt_{ROOM}")
    assert await tg.state(OWNER) is None
    assert TaskScheduler().get_task(ROOM) is None


async def test_draw_during_scheduling_is_not_followed_by_another(tg, session):
    room = await _room(session)
    await tg.click(OWNER, f"room_change-game-dt_{ROOM}")
    await tg.click(OWNER, f"cal_day_{TOMORROW}")
    await _draw_results(session, room)

    await tg.click(OWNER, "cal_time_1800_2100")
    assert TaskScheduler().get_task(ROOM) is None
    assert (await get_room(session, ROOM)).is_closed
    assert len(await game_results(session, ROOM)) == 3
    assert await tg.state(OWNER) is None


async def test_forged_time_range_is_ignored(tg, session):
    await _room(session)
    await tg.click(OWNER, f"room_change-game-dt_{ROOM}")
    await tg.click(OWNER, f"cal_day_{TOMORROW}")
    await tg.click(OWNER, "cal_time_0000_2359")
    assert TaskScheduler().get_task(ROOM) is None


async def test_game_menu_ends_unfinished_timezone_flow(tg, session):
    await _room(session)
    await tg.click(OWNER, f"change_time_zone_{ROOM}")
    await tg.click(OWNER, f"room_start-game_{ROOM}")
    assert await tg.state(OWNER) is None
