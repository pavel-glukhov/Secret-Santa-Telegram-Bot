"""Anonymous chat after the draw: delivery, limits, FSM data, dead buttons."""
import json

import pytest
from sqlalchemy import insert

from app.core.database.models import GameResult
from tests.factories import make_room, make_user, user_messages

A, B, C = 1001, 2002, 3003  # santa chain: A -> B -> C -> A
ROOM = 890456


async def _room_after_draw(session):
    for uid in (A, B, C):
        await make_user(session, uid, language="eng")
    room = await make_room(session, owner_id=A, number=ROOM, name="Family", members=(B, C), is_closed=True)
    for sender, recipient in ((A, B), (B, C), (C, A)):
        await session.execute(insert(GameResult).values(room_id=room.id, sender_id=sender, recipient_id=recipient))
    await session.commit()


@pytest.mark.parametrize("button", ["room_closed-con-rec", "room_closed-con-san"])
async def test_flow_data_is_json_serializable(tg, session, button):
    await _room_after_draw(session)
    await tg.click(A, f"{button}_{ROOM}")
    json.dumps(await tg.data(A))


async def test_message_to_a_user_who_blocked_the_bot_is_reported(tg, session):
    await _room_after_draw(session)
    tg.api.blocked.add(B)
    await tg.click(A, f"room_closed-con-rec_{ROOM}")
    await tg.send(A, "Hi")
    assert "not delivered" in tg.last_text(A)
    assert await user_messages(session) == []
    assert await tg.state(A) is None


async def test_too_long_message_is_refused_with_the_limit(tg, session):
    await _room_after_draw(session)
    await tg.click(A, f"room_closed-con-rec_{ROOM}")
    await tg.send(A, "&" * 4000)  # escaped, it is far over the Telegram limit
    assert tg.messages(B) == []
    assert "3000" in tg.last_text(A)
    await tg.send(A, "short")
    assert "short" in "\n".join(m.text for m in tg.messages(B))


@pytest.mark.parametrize("data", ["room_closed-con-rec_no_ed", "room_closed-con-san_no_ed",
                                  f"room_closed-con-rec_no_ed_{ROOM}"])
async def test_buttons_without_a_room_do_not_start_a_chat(tg, session, data):
    await _room_after_draw(session)
    await make_user(session, 4004, language="eng")
    await tg.click(4004, data)
    assert await tg.state(4004) is None
