"""Changing the wish of a room (ChangeWish)."""
import json

from tests.factories import get_room, make_room, make_user, wish_of

OWNER, MEMBER = 1001, 2002
ROOM = 567812


async def _room(session, **fields):
    await make_user(session, OWNER, language="eng")
    await make_user(session, MEMBER, language="eng")
    return await make_room(session, owner_id=OWNER, number=ROOM, name="Family", members=(MEMBER,),
                           wishes={MEMBER: "Socks"}, **fields)


async def test_flow_data_is_json_serializable(tg, session):
    await _room(session)
    await tg.click(MEMBER, f"room_change-wish_{ROOM}")
    json.dumps(await tg.data(MEMBER))


async def test_wish_of_spaces_only_is_not_stored(tg, session):
    await _room(session)
    await tg.click(MEMBER, f"room_change-wish_{ROOM}")
    await tg.send(MEMBER, "   ")
    assert await wish_of(session, MEMBER, ROOM) == "Socks"
    await tg.send(MEMBER, " Book ")
    assert await wish_of(session, MEMBER, ROOM) == "Book"


async def test_finished_room_offers_no_wish_change(tg, session):
    await _room(session, is_closed=True)
    await tg.click(MEMBER, f"room_show-wish_{ROOM}")
    assert "Socks" in tg.last_text(MEMBER)
    assert f"room_change-wish_{ROOM}" not in tg.callback_data(MEMBER)

    await tg.click(MEMBER, f"room_change-wish_{ROOM}")
    assert await tg.state(MEMBER) is None


async def test_draw_while_typing_keeps_the_wish_and_ends_the_flow(tg, session):
    room = await _room(session)
    await tg.click(MEMBER, f"room_change-wish_{ROOM}")
    room.is_closed = True
    await session.commit()

    await tg.send(MEMBER, "Book")
    assert await wish_of(session, MEMBER, ROOM) == "Socks"
    assert await tg.state(MEMBER) is None
