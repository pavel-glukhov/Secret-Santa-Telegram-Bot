"""Choosing the draw time with the calendar: day, then a time range."""
from datetime import date, datetime, timedelta

import pytz
from dateutil.relativedelta import relativedelta

from app.bot.states.start_game_states import DateTimePicker
from app.core.scheduler.operations import TaskScheduler
from tests.factories import get_room, make_room, make_user

OWNER, U2, U3 = 1001, 2002, 3003
ROOM = 789014
TZ = "Pacific/Kiritimati"  # UTC+14: the owner's "today" differs from the server's


async def _room(session, owner_tz=TZ):
    await make_user(session, OWNER, language="eng", timezone=owner_tz)
    for uid in (U2, U3):
        await make_user(session, uid, language="eng")
    await make_room(session, owner_id=OWNER, number=ROOM, members=(U2, U3))


def _owner_today() -> date:
    return datetime.now(pytz.timezone(TZ)).date()


def _day_buttons(tg) -> list[str]:
    return [d for d in tg.callback_data(OWNER) if d.startswith("cal_day_")]


async def test_calendar_offers_days_from_today_in_owner_timezone(tg, session):
    await _room(session)
    await tg.click(OWNER, f"room_change-game-dt_{ROOM}")
    today = _owner_today()
    days = _day_buttons(tg)
    assert f"cal_day_{today.isoformat()}" in days
    assert all(date.fromisoformat(d.removeprefix("cal_day_")) >= today for d in days)
    assert "cancel" in tg.callback_data(OWNER)


async def test_calendar_cannot_go_to_past_month(tg, session):
    await _room(session)
    await tg.click(OWNER, f"room_change-game-dt_{ROOM}")
    prev = _owner_today().replace(day=1) - relativedelta(months=1)
    assert f"cal_month_{prev.year}_{prev.month}" not in tg.callback_data(OWNER)

    await tg.click(OWNER, f"cal_month_{prev.year}_{prev.month}")  # forged
    assert all(date.fromisoformat(d.removeprefix("cal_day_")) >= _owner_today() for d in _day_buttons(tg))


async def test_calendar_next_month(tg, session):
    await _room(session)
    await tg.click(OWNER, f"room_change-game-dt_{ROOM}")
    nxt = _owner_today().replace(day=1) + relativedelta(months=1)
    await tg.click(OWNER, f"cal_month_{nxt.year}_{nxt.month}")
    assert f"cal_day_{nxt.isoformat()}" in _day_buttons(tg)
    assert await tg.state(OWNER) == DateTimePicker.picking_datetime.state


async def test_choosing_day_then_range_schedules_draw_inside_range(tg, session):
    await _room(session)
    day = _owner_today() + timedelta(days=3)
    await tg.click(OWNER, f"room_change-game-dt_{ROOM}")
    await tg.click(OWNER, f"cal_day_{day.isoformat()}")

    ranges = [d for d in tg.callback_data(OWNER) if d.startswith("cal_time_")]
    assert len(ranges) == 7, "every range of a future day is offered"
    assert day.strftime("%d.%m.%Y") in tg.last_text(OWNER)

    await tg.click(OWNER, "cal_time_1800_2100")
    job = TaskScheduler().get_task(ROOM)
    assert job is not None
    local = job.next_run_time.astimezone(pytz.timezone(TZ))
    assert local.date() == day and 18 <= local.hour < 21
    assert await tg.state(OWNER) is None
    assert (await get_room(session, ROOM)).started_at is not None


async def test_last_range_of_the_day_ends_at_midnight(tg, session):
    await _room(session)
    day = _owner_today() + timedelta(days=3)
    await tg.click(OWNER, f"room_change-game-dt_{ROOM}")
    await tg.click(OWNER, f"cal_day_{day.isoformat()}")
    await tg.click(OWNER, "cal_time_2100_0000")
    local = TaskScheduler().get_task(ROOM).next_run_time.astimezone(pytz.timezone(TZ))
    assert local.date() == day and local.hour >= 21


async def test_forged_past_day_is_ignored(tg, session):
    await _room(session)
    await tg.click(OWNER, f"room_change-game-dt_{ROOM}")
    await tg.click(OWNER, f"cal_day_{(_owner_today() - timedelta(days=1)).isoformat()}")
    assert not [d for d in tg.callback_data(OWNER) if d.startswith("cal_time_")]
    assert TaskScheduler().get_task(ROOM) is None


async def test_calendar_buttons_outside_the_flow_do_nothing(tg, session):
    await _room(session)
    await tg.click(OWNER, f"cal_day_{(_owner_today() + timedelta(days=2)).isoformat()}")
    await tg.click(OWNER, "cal_time_1800_2100")
    assert TaskScheduler().get_task(ROOM) is None


async def test_member_cannot_use_calendar_of_owner_flow(tg, session):
    """Calendar callbacks check the room from the FSM data: a member has no such flow."""
    await _room(session)
    await tg.click(U2, f"room_change-game-dt_{ROOM}")
    await tg.click(U2, f"cal_day_{(_owner_today() + timedelta(days=2)).isoformat()}")
    await tg.click(U2, "cal_time_1800_2100")
    assert TaskScheduler().get_task(ROOM) is None


async def test_typed_garbage_explains_the_format(tg, session):
    await _room(session)
    await tg.click(OWNER, f"room_change-game-dt_{ROOM}")
    await tg.send(OWNER, "tomorrow evening")
    tomorrow = (_owner_today() + timedelta(days=1)).strftime("%d.%m.%Y")
    assert f"{tomorrow} 18:00" in tg.last_text(OWNER)
    assert await tg.state(OWNER) == DateTimePicker.picking_datetime.state


async def test_a_date_typed_as_the_bot_shows_it_is_understood(tg, session):
    await _room(session)
    day = _owner_today() + timedelta(days=2)
    await tg.click(OWNER, f"room_change-game-dt_{ROOM}")
    await tg.send(OWNER, f"{day:%d.%m.%Y} 18:30")
    local = TaskScheduler().get_task(ROOM).next_run_time.astimezone(pytz.timezone(TZ))
    assert (local.date(), local.hour, local.minute) == (day, 18, 30)
    assert f"{day:%d.%m.%Y} 18:30" in tg.last_text(OWNER)
