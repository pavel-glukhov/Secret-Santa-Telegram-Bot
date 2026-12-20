"""The gift day: chosen by the owner, shown to the members, a reminder two days before."""
from datetime import date, datetime, time, timedelta

from app.bot.communication.exchange_reminder import send_exchange_reminder
from app.bot.communication.result_mailing import send_result_of_game
from app.core.database.models import DELIVERY_IN_PERSON, GameResult
from app.core.scheduler.operations import EXCHANGE, TaskScheduler, room_task_id
from tests.factories import get_room, make_room, make_user

OWNER, U2, U3 = 1001, 2002, 3003
ROOM = 790933
TYPED = "%Y-%m-%d %H:%M"
DAY = "%d.%m.%Y"


async def _room(session, **fields):
    await make_user(session, OWNER, language="eng", first_name="Olga")
    await make_user(session, U2, language="eng", first_name="Boris")
    await make_user(session, U3, language="ru", first_name="Vera")
    return await make_room(session, owner_id=OWNER, number=ROOM, name="Family", members=(U2, U3), **fields)


async def _pick(tg, day: date):
    await tg.click(OWNER, f"room_exchange-date_{ROOM}")
    await tg.click(OWNER, f"cal_day_{day.isoformat()}")


async def _schedule_draw(tg, when: datetime):
    await tg.click(OWNER, f"room_change-game-dt_{ROOM}")
    await tg.send(OWNER, when.strftime(TYPED))


def _exchange_job():
    return TaskScheduler().get_task(room_task_id(ROOM, EXCHANGE))


async def _held_draw(session, room):
    for sender, recipient in ((OWNER, U2), (U2, U3), (U3, OWNER)):
        session.add(GameResult(room_id=room.id, sender_id=sender, recipient_id=recipient))
    room.is_closed = True
    await session.commit()


async def test_settings_lead_to_the_gift_day(tg, session):
    await _room(session)

    await tg.click(OWNER, f"room_config_{ROOM}")

    assert f"room_exchange-date_{ROOM}" in tg.callback_data(OWNER)


async def test_owner_picks_the_gift_day(tg, session):
    await _room(session)
    day = date.today() + timedelta(days=10)

    await _pick(tg, day)

    assert (await get_room(session, ROOM)).exchange_date == day
    assert day.strftime(DAY) in tg.last_text(OWNER)
    job = _exchange_job()
    assert job is not None
    assert job.next_run_time.replace(tzinfo=None) == datetime.combine(day - timedelta(days=2), time(12, 0))


async def test_days_before_today_cannot_be_picked(tg, session):
    await _room(session)

    await _pick(tg, date.today() - timedelta(days=1))

    assert (await get_room(session, ROOM)).exchange_date is None


async def test_days_before_the_draw_cannot_be_picked(tg, session):
    await _room(session)
    draw = (datetime.now() + timedelta(days=8)).replace(hour=12, minute=0)
    await _schedule_draw(tg, draw)

    await _pick(tg, draw.date() - timedelta(days=1))
    assert (await get_room(session, ROOM)).exchange_date is None

    await tg.click(OWNER, f"cal_day_{draw.date().isoformat()}")
    assert (await get_room(session, ROOM)).exchange_date == draw.date(), "the draw day itself is fine"


async def test_a_gift_day_too_close_gets_no_reminder(tg, session):
    await _room(session)

    await _pick(tg, date.today() + timedelta(days=1))

    assert (await get_room(session, ROOM)).exchange_date is not None
    assert _exchange_job() is None


async def test_owner_removes_the_gift_day(tg, session):
    await _room(session)
    await _pick(tg, date.today() + timedelta(days=10))

    await tg.click(OWNER, f"room_exchange-date_{ROOM}")
    assert f"room_exchange-date-remove_{ROOM}" in tg.callback_data(OWNER)
    await tg.click(OWNER, f"room_exchange-date-remove_{ROOM}")

    assert (await get_room(session, ROOM)).exchange_date is None
    assert _exchange_job() is None


async def test_a_member_cannot_set_the_gift_day(tg, session):
    await _room(session)

    await tg.click(U2, f"room_exchange-date_{ROOM}")
    await tg.click(U2, f"cal_day_{(date.today() + timedelta(days=5)).isoformat()}")

    assert (await get_room(session, ROOM)).exchange_date is None


async def test_the_gift_day_is_locked_after_the_draw(tg, session):
    room = await _room(session)
    await _held_draw(session, room)

    await tg.click(OWNER, f"room_exchange-date_{ROOM}")

    assert "can't be changed" in tg.last_text(OWNER)
    assert (await get_room(session, ROOM)).exchange_date is None


async def test_members_see_the_gift_day_in_the_room_menu(tg, session):
    day = date.today() + timedelta(days=10)
    await _room(session, exchange_date=day)

    await tg.click(U2, f"room_menu_{ROOM}")

    assert f"Gift day: <b>{day.strftime(DAY)}</b>" in tg.last_text(U2)


async def test_the_draw_notice_and_the_result_tell_the_gift_day(tg, session):
    day = date.today() + timedelta(days=10)
    await _room(session, exchange_date=day)

    await _schedule_draw(tg, datetime.now() + timedelta(days=3))
    assert day.strftime(DAY) in tg.last_text(U2)
    assert "Вручение подарков" in tg.last_text(U3)

    await send_result_of_game(room_number=ROOM)
    assert "Gift day" in tg.last_text(U2) and day.strftime(DAY) in tg.last_text(U2)


async def test_moving_the_draw_past_the_gift_day_clears_it(tg, session):
    await _room(session)
    await _pick(tg, date.today() + timedelta(days=4))
    assert _exchange_job() is not None

    await _schedule_draw(tg, datetime.now() + timedelta(days=6))

    assert (await get_room(session, ROOM)).exchange_date is None
    assert _exchange_job() is None
    assert "pick a new one" in tg.last_text(OWNER)


async def test_santas_are_reminded_with_the_recipient_under_a_spoiler(tg, session):
    day = date.today() + timedelta(days=2)
    room = await _room(session, exchange_date=day)
    await _held_draw(session, room)

    await send_exchange_reminder(room_number=ROOM, exchange_date=day.isoformat())

    reminder = tg.last_text(OWNER)
    assert "<tg-spoiler><b>Boris</b></tg-spoiler>" in reminder
    assert day.strftime(DAY) in reminder and "hasn't been sent" in reminder
    assert "<tg-spoiler><b>Vera</b></tg-spoiler>" in tg.last_text(U2)
    assert "Скоро вручение подарков" in tg.last_text(U3)


async def test_in_person_santas_are_told_to_bring_the_gift(tg, session):
    day = date.today() + timedelta(days=2)
    room = await _room(session, exchange_date=day, delivery_mode=DELIVERY_IN_PERSON)
    await _held_draw(session, room)

    await send_exchange_reminder(room_number=ROOM, exchange_date=day.isoformat())

    assert "bring your gift" in tg.last_text(OWNER)


async def test_no_reminder_before_the_draw_or_for_another_day(tg, session):
    day = date.today() + timedelta(days=2)
    room = await _room(session, exchange_date=day)

    await send_exchange_reminder(room_number=ROOM, exchange_date=day.isoformat())
    assert tg.messages(OWNER) == []

    await _held_draw(session, room)
    await send_exchange_reminder(room_number=ROOM, exchange_date=(day - timedelta(days=1)).isoformat())
    assert tg.messages(OWNER) == []
