"""Scheduling the draw (DateTimePicker FSM) and the draw itself."""
import asyncio
from collections import Counter
from datetime import datetime, timedelta

import pytz

from app.bot.communication.result_mailing import send_result_of_game
from app.bot.states.start_game_states import DateTimePicker
from app.core.scheduler.operations import TaskScheduler
from tests.factories import (game_results, get_room, get_user, make_room,
                             make_user)

OWNER, U2, U3, U4 = 1001, 2002, 3003, 4004
ROOM = 789012


async def _room_with(session, users, language="eng", owner_tz=None, wishes=None, **room_fields):
    for uid in users:
        await make_user(session, uid, language=language,
                        timezone=owner_tz if uid == OWNER else None)
    await make_room(session, owner_id=OWNER, number=ROOM, name="Family", budget="100",
                    members=tuple(users), wishes=wishes or {u: f"wish of {u}" for u in users},
                    **room_fields)


# --- game menu --------------------------------------------------------------

async def test_game_menu_requires_three_players(tg, session):
    await _room_with(session, [OWNER, U2])
    await tg.click(OWNER, f"room_start-game_{ROOM}")
    assert f"change_time_zone_{ROOM}" not in tg.callback_data(OWNER)


async def test_game_menu_with_enough_players(tg, session):
    await _room_with(session, [OWNER, U2, U3])
    await tg.click(OWNER, f"room_start-game_{ROOM}")
    data = tg.callback_data(OWNER)
    assert f"room_change-game-dt_{ROOM}" in data and f"change_time_zone_{ROOM}" in data


# --- scheduling FSM ---------------------------------------------------------

async def test_schedule_prompt_tells_how_to_enter_date(tg, session):
    """The prompt says 'choose the desired day', so it must offer something to choose
    from (a calendar) - otherwise the user cannot know the expected input."""
    await _room_with(session, [OWNER, U2, U3])
    await tg.click(OWNER, f"room_change-game-dt_{ROOM}")
    assert await tg.state(OWNER) == DateTimePicker.picking_datetime.state
    assert tg.buttons(OWNER), "prompt has no keyboard to choose a day"


async def test_invalid_datetime_keeps_state(tg, session):
    await _room_with(session, [OWNER, U2, U3])
    await tg.click(OWNER, f"room_change-game-dt_{ROOM}")
    await tg.send(OWNER, "tomorrow evening")
    assert await tg.state(OWNER) == DateTimePicker.picking_datetime.state
    assert TaskScheduler().get_task(ROOM) is None


async def test_past_datetime_is_refused(tg, session):
    await _room_with(session, [OWNER, U2, U3])
    await tg.click(OWNER, f"room_change-game-dt_{ROOM}")
    await tg.send(OWNER, (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d %H:%M"))
    assert TaskScheduler().get_task(ROOM) is None
    assert f"room_change-game-dt_{ROOM}" in tg.callback_data(OWNER)


async def test_schedule_draw(tg, session):
    await _room_with(session, [OWNER, U2, U3])
    when = datetime.now() + timedelta(days=2)
    await tg.click(OWNER, f"room_change-game-dt_{ROOM}")
    await tg.send(OWNER, when.strftime("%Y-%m-%d %H:%M"))

    assert await tg.state(OWNER) is None
    job = TaskScheduler().get_task(ROOM)
    assert job is not None
    assert job.kwargs["room_number"] == ROOM
    room = await get_room(session, ROOM)
    assert room.started_at is not None and room.is_closed is False


async def test_draw_time_respects_user_timezone(tg, session):
    """Owner in UTC+14 types 2 days ahead 10:00 -> the job must fire at 10:00 of UTC+14."""
    tz_name = "Pacific/Kiritimati"
    await _room_with(session, [OWNER, U2, U3], owner_tz=tz_name)
    tz = pytz.timezone(tz_name)
    local = (datetime.now(tz) + timedelta(days=2)).replace(hour=10, minute=0, second=0, microsecond=0)
    await tg.click(OWNER, f"room_change-game-dt_{ROOM}")
    await tg.send(OWNER, local.strftime("%Y-%m-%d %H:%M"))

    job = TaskScheduler().get_task(ROOM)
    assert job is not None
    assert job.next_run_time == local, (job.next_run_time, local)


async def test_rescheduling_replaces_job(tg, session):
    await _room_with(session, [OWNER, U2, U3])
    for days in (2, 5):
        await tg.click(OWNER, f"room_change-game-dt_{ROOM}")
        await tg.send(OWNER, (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%d %H:%M"))
    jobs = [j for j in TaskScheduler().get_all_tasks() if j.id == str(ROOM)]
    assert len(jobs) == 1
    assert jobs[0].next_run_time.date() == (datetime.now() + timedelta(days=5)).date()


async def test_scheduled_job_from_store_runs_the_draw(tg, session):
    """The job is restored from RedisJobStore and executed with its stored kwargs."""
    await _room_with(session, [OWNER, U2, U3])
    await tg.click(OWNER, f"room_change-game-dt_{ROOM}")
    await tg.send(OWNER, (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%d %H:%M"))
    job = TaskScheduler().get_task(ROOM)
    await job.func(*job.args, **job.kwargs)
    assert len(await game_results(session, ROOM)) == 3


# --- the draw -----------------------------------------------------------------

def _assert_single_cycle_derangement(results, players):
    senders = Counter(r.sender_id for r in results)
    recipients = Counter(r.recipient_id for r in results)
    assert set(senders) == set(players) and all(c == 1 for c in senders.values())
    assert set(recipients) == set(players) and all(c == 1 for c in recipients.values())
    assert all(r.sender_id != r.recipient_id for r in results)


async def test_draw_assigns_everyone_and_sends_results(tg, session):
    players = [OWNER, U2, U3, U4]
    await _room_with(session, players)
    await send_result_of_game(room_number=ROOM, semaphore=asyncio.Semaphore(1))

    results = await game_results(session, ROOM)
    _assert_single_cycle_derangement(results, players)
    assert (await get_room(session, ROOM)).is_closed is True

    for r in results:
        msgs = tg.messages(r.sender_id)
        assert len(msgs) == 1, f"santa {r.sender_id} must get exactly one result message"
        assert f"wish of {r.recipient_id}" in msgs[0].text
    assert tg.api.errors == []


async def test_draw_with_players_who_never_chose_language(tg, session):
    """Users get language=NULL until they pick one explicitly (the UI falls back to 'ru')."""
    players = [OWNER, U2, U3]
    await _room_with(session, players, language=None)
    await send_result_of_game(room_number=ROOM, semaphore=asyncio.Semaphore(1))
    assert len(await game_results(session, ROOM)) == 3
    assert all(len(tg.messages(p)) == 1 for p in players)


async def test_draw_result_with_html_in_wish_is_delivered(tg, session):
    players = [OWNER, U2, U3]
    await _room_with(session, players, wishes={OWNER: "I <3 books", U2: "a & b", U3: "<b>bold"})
    await send_result_of_game(room_number=ROOM, semaphore=asyncio.Semaphore(1))
    assert tg.api.errors == []
    assert all(len(tg.messages(p)) == 1 for p in players)


async def test_draw_skips_user_who_blocked_bot(tg, session):
    players = [OWNER, U2, U3, U4]
    await _room_with(session, players)
    tg.api.blocked.add(U4)
    await send_result_of_game(room_number=ROOM, semaphore=asyncio.Semaphore(1))

    results = await game_results(session, ROOM)
    _assert_single_cycle_derangement(results, [OWNER, U2, U3])
    assert (await get_user(session, U4)).is_active is False


async def test_draw_with_not_enough_active_players_notifies_owner(tg, session):
    await _room_with(session, [OWNER, U2, U3])
    tg.api.blocked.add(U3)
    TaskScheduler().add_task(task_func=send_result_of_game, date_time=datetime.now() + timedelta(days=1),
                             task_id=ROOM, room_number=ROOM, semaphore=asyncio.Semaphore(1))

    await send_result_of_game(room_number=ROOM, semaphore=asyncio.Semaphore(1))

    assert await game_results(session, ROOM) == []
    assert (await get_room(session, ROOM)).is_closed is True
    assert TaskScheduler().get_task(ROOM) is None
    assert len(tg.messages(OWNER)) == 1
    assert tg.messages(U2) == []


async def test_draw_for_deleted_room_does_not_crash(tg, session):
    """A job may outlive its room (room deleted while draw is scheduled)."""
    await make_user(session, OWNER, language="eng")
    await send_result_of_game(room_number=ROOM, semaphore=asyncio.Semaphore(1))


async def test_results_menu_button_works(tg, session):
    await _room_with(session, [OWNER, U2, U3])
    await send_result_of_game(room_number=ROOM, semaphore=asyncio.Semaphore(1))
    msg = tg.last_message(U2)
    data = tg.callback_data(U2)
    assert data, "result message must have a menu button"
    await tg.click(U2, data[0], message_id=msg.message_id)
    assert "menu_user_profile" in tg.callback_data(U2)
