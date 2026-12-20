"""Room settings flows: access lost during a flow, confirmation, FSM data."""
import json

import pytest

from tests.factories import get_room, make_room, make_user

OWNER, MEMBER = 1001, 2002
ROOM = 456124
UNAVAILABLE = "This room is not available: it was deleted or you no longer have access to it."


async def _setup(session):
    await make_user(session, OWNER, language="eng")
    await make_user(session, MEMBER, language="eng", username="member")
    return await make_room(session, owner_id=OWNER, number=ROOM, name="Family", members=(MEMBER,))


@pytest.mark.parametrize("button", ["room_change-name", "room_change-budget",
                                    "room_change-owner", "room_delete"])
async def test_flow_data_is_json_serializable(tg, session, button):
    await _setup(session)
    await tg.click(OWNER, f"{button}_{ROOM}")
    json.dumps(await tg.data(OWNER))


async def test_owner_who_gave_the_room_away_during_a_flow_is_told(tg, session):
    room = await _setup(session)
    await tg.click(OWNER, f"room_change-name_{ROOM}")
    room.owner_id = MEMBER  # e.g. transferred from another device
    await session.commit()

    await tg.send(OWNER, "Mine")
    assert tg.last_text(OWNER) == UNAVAILABLE
    assert await tg.state(OWNER) is None
    assert (await get_room(session, ROOM)).name == "Family"


async def test_room_deleted_during_a_flow_ends_the_flow(tg, session):
    room = await _setup(session)
    await tg.click(OWNER, f"room_change-budget_{ROOM}")
    await session.delete(room)
    await session.commit()

    await tg.send(OWNER, "500")
    assert tg.last_text(OWNER) == UNAVAILABLE
    assert await tg.state(OWNER) is None


@pytest.mark.parametrize("typed", ["Confirm", "  confirm  ", "CONFIRM"])
async def test_confirmation_word_ignores_case_and_spaces(tg, session, typed):
    await _setup(session)
    await tg.click(OWNER, f"room_delete_{ROOM}")
    await tg.send(OWNER, typed)
    assert await get_room(session, ROOM) is None
