"""JoinRoom details: room numbers from the client, a room gone meanwhile, FSM data."""
import json

import pytest

from app.bot.states.rooms_states import JoinRoom
from tests.factories import make_room, make_user, member_ids, wish_of

OWNER, GUEST = 1001, 2002
ROOM = 456123
NUMBER_ERROR = "The room number can contain only digits, try again."
ROOM_GONE = "The room you entered does not exist, or the game is over."


async def _setup(session, **room_fields):
    await make_user(session, OWNER, language="eng")
    await make_user(session, GUEST, language="eng")
    return await make_room(session, owner_id=OWNER, number=ROOM, **room_fields)


@pytest.mark.parametrize("typed", ["1234567890123", "²", "12 34", "-123"])
async def test_not_a_room_number_is_refused(tg, session, typed):
    """10+ digits do not fit rooms.number (INTEGER): PostgreSQL would fail the query."""
    await _setup(session)
    await tg.click(GUEST, "menu_join_room")
    await tg.send(GUEST, typed)
    assert tg.last_text(GUEST) == NUMBER_ERROR
    assert await tg.state(GUEST) == JoinRoom.waiting_for_room_number.state


@pytest.mark.parametrize("data", ["room_menu_²", "room_menu_12345678901234", "room_invite_99999999999"])
async def test_forged_room_numbers_in_buttons_do_not_crash(tg, session, data):
    await _setup(session)
    await tg.click(GUEST, data)


async def test_invitation_link_with_too_long_number_opens_menu(tg, session):
    await _setup(session)
    await tg.send(GUEST, "/start room_123456789012345")
    assert "menu_join_room" in tg.callback_data(GUEST)


async def test_room_deleted_before_the_wish_is_sent(tg, session):
    room = await _setup(session)
    await tg.click(GUEST, "menu_join_room")
    await tg.send(GUEST, str(ROOM))
    await session.delete(room)
    await session.commit()

    await tg.send(GUEST, "Tea")
    assert tg.last_text(GUEST) == ROOM_GONE
    assert await tg.state(GUEST) is None


async def test_draw_held_before_the_wish_is_sent(tg, session):
    room = await _setup(session)
    await tg.click(GUEST, f"room_invite_{ROOM}")
    room.is_closed = True
    await session.commit()

    await tg.send(GUEST, "Tea")
    assert tg.last_text(GUEST) == ROOM_GONE
    assert await member_ids(session, ROOM) == {OWNER}


async def test_join_stores_the_wish_once_and_data_is_serializable(tg, session):
    await _setup(session)
    await tg.click(GUEST, "menu_join_room")
    json.dumps(await tg.data(GUEST))
    await tg.send(GUEST, str(ROOM))
    data = await tg.data(GUEST)
    json.dumps(data)
    assert data["room_number"] == ROOM
    await tg.send(GUEST, "Tea")
    assert await wish_of(session, GUEST, ROOM) == "Tea"
    assert f"room_menu_{ROOM}" in tg.callback_data(GUEST)


async def test_invitation_when_already_member_leads_to_the_room(tg, session):
    await _setup(session)
    await tg.click(OWNER, f"room_invite_{ROOM}")
    assert tg.callback_data(OWNER) == [f"room_menu_{ROOM}"]
