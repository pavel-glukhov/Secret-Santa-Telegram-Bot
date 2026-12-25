"""A day before the draw the members who are not ready are reminded and the owner gets a summary."""
from datetime import datetime, timedelta

from app.bot.communication.draw_reminder import send_draw_reminder
from app.core.config.app_config import load_config
from app.core.database.models import DELIVERY_IN_PERSON
from app.core.encryption import CryptData
from app.core.scheduler.operations import REMINDER, TaskScheduler, room_task_id
from tests.factories import make_room, make_user

OWNER, U2, U3, U4 = 1001, 2002, 3003, 4004
ROOM = 790877
TYPED = "%Y-%m-%d %H:%M"
CRYPT = CryptData(load_config().encryption.key)
CONTACTS = {"encrypted_address": CRYPT.encrypt("address"), "encrypted_number": CRYPT.encrypt("number")}


def job():
    """A job function the RedisJobStore can store by reference."""


def _reminder():
    return TaskScheduler().get_task(room_task_id(ROOM, REMINDER))


async def _schedule(tg, when: datetime):
    await tg.click(OWNER, f"room_change-game-dt_{ROOM}")
    await tg.send(OWNER, when.strftime(TYPED))


def _draw_in(hours: float):
    TaskScheduler().add_task(job, datetime.now() + timedelta(hours=hours), room_task_id(ROOM))


async def _room(session, owner_ready=True, wishes=None, contacts=None, **fields):
    """U2 is ready, U3 has no wish, U4 has no address and phone, unless given otherwise."""
    contacts = contacts or {U2: True, U3: True, U4: False}
    await make_user(session, OWNER, language="eng", first_name="Olga", **(CONTACTS if owner_ready else {}))
    for uid in (U2, U3, U4):
        await make_user(session, uid, language="eng", first_name=f"Player{uid}",
                        **(CONTACTS if contacts[uid] else {}))
    if wishes is None:
        wishes = {U2: "socks", U4: "tea"}
    if owner_ready:
        wishes.setdefault(OWNER, "books")
    await make_room(session, owner_id=OWNER, number=ROOM, name="Family",
                    members=(U2, U3, U4), wishes=wishes, **fields)


async def test_scheduling_the_draw_sets_the_reminder_a_day_before(tg, session):
    await _room(session)
    when = (datetime.now() + timedelta(days=3)).replace(second=0, microsecond=0)

    await _schedule(tg, when)

    draw, reminder = TaskScheduler().get_task(ROOM), _reminder()
    assert reminder is not None
    assert draw.next_run_time - reminder.next_run_time == timedelta(hours=24)


async def test_moving_the_draw_moves_the_reminder(tg, session):
    await _room(session)
    await _schedule(tg, datetime.now() + timedelta(days=3))

    await _schedule(tg, datetime.now() + timedelta(days=6))

    reminders = [j for j in TaskScheduler().get_all_tasks() if j.id == room_task_id(ROOM, REMINDER)]
    assert len(reminders) == 1
    assert TaskScheduler().get_task(ROOM).next_run_time - reminders[0].next_run_time == timedelta(hours=24)


async def test_a_draw_less_than_a_day_away_gets_no_reminder(tg, session):
    await _room(session)
    await _schedule(tg, datetime.now() + timedelta(days=3))

    await _schedule(tg, datetime.now() + timedelta(hours=5))

    assert TaskScheduler().get_task(ROOM) is not None
    assert _reminder() is None


async def test_only_members_who_are_not_ready_are_reminded(tg, session):
    await _room(session)
    _draw_in(20)

    await send_draw_reminder(room_number=ROOM)

    assert tg.messages(U2) == []
    no_wish, no_contacts = tg.last_text(U3), tg.last_text(U4)
    assert "Family" in no_wish and "gift wishes" in no_wish
    assert "address" not in no_wish and "phone" not in no_wish
    assert "address" in no_contacts and "phone number" in no_contacts and "wishes" not in no_contacts
    assert tg.callback_data(U3) == [f"room_menu_{ROOM}"]
    assert tg.callback_data(U4) == ["menu_user_profile"]


async def test_owner_learns_how_many_are_ready_and_who_is_not(tg, session):
    await _room(session)
    _draw_in(20)

    await send_draw_reminder(room_number=ROOM)

    summary = tg.last_text(OWNER)
    assert len(tg.messages(OWNER)) == 1
    assert "<b>2</b> of <b>4</b>" in summary
    assert "Player3003" in summary and "Player4004" in summary
    assert "Player2002" not in summary and "Olga" not in summary
    assert "You're still missing" not in summary


async def test_owner_who_is_not_ready_is_told_in_the_summary(tg, session):
    await _room(session, owner_ready=False)
    _draw_in(20)

    await send_draw_reminder(room_number=ROOM)

    summary = tg.last_text(OWNER)
    assert len(tg.messages(OWNER)) == 1
    assert "<b>1</b> of <b>4</b>" in summary
    assert "You're still missing" in summary and "gift wishes" in summary
    assert "Olga" not in summary


async def test_everyone_ready(tg, session):
    await _room(session, wishes={U2: "a", U3: "b", U4: "c"}, contacts={U2: True, U3: True, U4: True})
    _draw_in(20)

    await send_draw_reminder(room_number=ROOM)

    assert all(tg.messages(uid) == [] for uid in (U2, U3, U4))
    assert "everyone is ready" in tg.last_text(OWNER)


async def test_gifts_handed_over_in_person_need_only_wishes(tg, session):
    await _room(session, delivery_mode=DELIVERY_IN_PERSON)
    _draw_in(20)

    await send_draw_reminder(room_number=ROOM)

    assert tg.messages(U4) == [], "no address and phone are needed"
    assert "gift wishes" in tg.last_text(U3)
    assert "<b>3</b> of <b>4</b>" in tg.last_text(OWNER)


async def test_nothing_is_sent_without_a_draw_ahead(tg, session):
    await _room(session)

    await send_draw_reminder(room_number=ROOM)

    assert all(tg.messages(uid) == [] for uid in (OWNER, U2, U3, U4))


async def test_nothing_is_sent_for_a_closed_room(tg, session):
    await _room(session, is_closed=True)
    _draw_in(20)

    await send_draw_reminder(room_number=ROOM)

    assert all(tg.messages(uid) == [] for uid in (OWNER, U2, U3, U4))


async def test_a_member_who_blocked_the_bot_does_not_stop_the_others(tg, session):
    await _room(session)
    tg.api.blocked.add(U3)
    _draw_in(20)

    await send_draw_reminder(room_number=ROOM)

    assert "phone number" in tg.last_text(U4)
    assert "<b>2</b> of <b>4</b>" in tg.last_text(OWNER)
