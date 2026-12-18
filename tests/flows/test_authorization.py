"""
Callback data comes from the client and must not be trusted: Telegram does not
guarantee that a callback_query was produced by a button the bot showed to
this user. Owner-only actions must check ownership on the server side.
"""
from datetime import datetime, timedelta

from app.core.scheduler.operations import TaskScheduler
from tests.factories import get_room, make_room, make_user, member_ids

OWNER = 1001
MEMBER = 2002
STRANGER = 3003
ROOM = 567890


async def _setup(session, **room_fields):
    await make_user(session, OWNER, language="eng", username="owner", timezone="UTC")
    await make_user(session, MEMBER, language="eng", username="member", timezone="UTC")
    await make_user(session, STRANGER, language="eng", username="stranger", timezone="UTC")
    await make_room(session, owner_id=OWNER, number=ROOM, name="Family", budget="100",
                    members=(MEMBER,), **room_fields)


async def test_member_cannot_delete_room(tg, session):
    await _setup(session)
    await tg.click(MEMBER, f"room_delete_{ROOM}")
    await tg.send(MEMBER, "confirm")
    assert await get_room(session, ROOM) is not None


async def test_stranger_cannot_delete_room(tg, session):
    await _setup(session)
    await tg.click(STRANGER, f"room_delete_{ROOM}")
    await tg.send(STRANGER, "confirm")
    assert await get_room(session, ROOM) is not None


async def test_member_cannot_rename_room(tg, session):
    await _setup(session)
    await tg.click(MEMBER, f"room_change-name_{ROOM}")
    await tg.send(MEMBER, "Hacked")
    assert (await get_room(session, ROOM)).name == "Family"


async def test_member_cannot_change_budget(tg, session):
    await _setup(session)
    await tg.click(MEMBER, f"room_change-budget_{ROOM}")
    await tg.send(MEMBER, "1")
    assert (await get_room(session, ROOM)).budget == "100"


async def test_member_cannot_take_ownership(tg, session):
    await _setup(session)
    await tg.click(MEMBER, f"room_change-owner_{ROOM}")
    await tg.send(MEMBER, "member")
    assert (await get_room(session, ROOM)).owner_id == OWNER


async def test_member_cannot_schedule_draw(tg, session):
    await _setup(session)
    when = (datetime.utcnow() + timedelta(days=2)).strftime("%Y-%m-%d %H:%M")
    await tg.click(MEMBER, f"room_change-game-dt_{ROOM}")
    await tg.send(MEMBER, when)
    assert TaskScheduler().get_task(ROOM) is None


async def test_member_cannot_reactivate_closed_room(tg, session):
    await _setup(session, is_closed=True)
    await tg.click(MEMBER, f"room_activate_{ROOM}")
    assert (await get_room(session, ROOM)).is_closed is True


async def test_stranger_cannot_see_member_list(tg, session):
    await _setup(session)
    await tg.click(STRANGER, f"room_member-list_{ROOM}")
    assert "@member" not in "\n".join(m.text for m in tg.messages(STRANGER))


async def test_stranger_cannot_open_room_settings(tg, session):
    await _setup(session)
    await tg.click(STRANGER, f"room_config_{ROOM}")
    assert f"room_delete_{ROOM}" not in tg.callback_data(STRANGER)


async def test_stranger_cannot_write_wish_into_foreign_room(tg, session):
    await _setup(session)
    await tg.click(STRANGER, f"room_change-wish_{ROOM}")
    await tg.send(STRANGER, "x")
    assert STRANGER not in await member_ids(session, ROOM)
    from tests.factories import wish_of
    assert await wish_of(session, STRANGER, ROOM) is None
