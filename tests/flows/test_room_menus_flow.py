"""Room menu of a finished room and room activation."""
from sqlalchemy import insert

from app.core.database.models import GameResult
from tests.factories import game_results, get_room, make_room, make_user

A, B, C, LATE = 1001, 2002, 3003, 4004  # LATE was unreachable at the draw
ROOM = 345678


async def _room_after_draw(session):
    for uid in (A, B, C, LATE):
        await make_user(session, uid, language="eng", first_name=f"Real{uid}")
    room = await make_room(session, owner_id=A, number=ROOM, name="Family",
                           members=(B, C, LATE), is_closed=True)
    for sender, recipient in ((A, B), (B, C), (C, A)):
        await session.execute(insert(GameResult).values(room_id=room.id, sender_id=sender, recipient_id=recipient))
    await session.commit()
    return room


async def test_member_left_out_of_the_draw_sees_why(tg, session):
    await _room_after_draw(session)
    await tg.click(LATE, f"room_menu_{ROOM}")
    assert "did not take part in the draw" in tg.last_text(LATE)
    assert tg.callback_data(LATE) == ["root_menu"]


async def test_room_after_a_draw_cannot_be_activated(tg, session):
    await _room_after_draw(session)
    await tg.click(A, f"room_activate_{ROOM}")
    assert (await get_room(session, ROOM)).is_closed
    assert len(await game_results(session, ROOM)) == 3
    assert f"room_closed-con-rec_{ROOM}" in tg.callback_data(A)


async def test_activating_an_open_room_shows_its_menu(tg, session):
    await make_user(session, A, language="eng")
    await make_room(session, owner_id=A, number=ROOM, name="Family")
    await tg.click(A, f"room_activate_{ROOM}")
    assert "reactivated" not in tg.last_text(A)
    assert f"room_config_{ROOM}" in tg.callback_data(A)


async def test_button_of_another_action_with_the_same_prefix_is_not_taken(tg, session):
    await make_user(session, A, language="eng")
    await make_room(session, owner_id=A, number=ROOM, name="Family")
    await tg.click(A, f"room_menu-old_{ROOM}")
    assert "Room management" not in (tg.last_text(A) or "")
