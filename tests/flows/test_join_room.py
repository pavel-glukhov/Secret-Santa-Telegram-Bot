"""JoinRoom FSM: by number from the menu and by invitation link."""
from app.bot.states.rooms_states import JoinRoom
from tests.factories import make_room, make_user, member_ids, wish_of

OWNER = 1001
GUEST = 2002
ROOM = 345678


async def _setup(session, **room_fields):
    await make_user(session, OWNER, language="eng")
    await make_user(session, GUEST, language="eng")
    await make_room(session, owner_id=OWNER, number=ROOM, name="Family",
                    wishes={OWNER: "Socks"}, **room_fields)


async def test_join_by_number(tg, session):
    await _setup(session)
    await tg.click(GUEST, "menu_join_room")
    assert await tg.state(GUEST) == JoinRoom.waiting_for_room_number.state

    await tg.send(GUEST, str(ROOM))
    assert await tg.state(GUEST) == JoinRoom.waiting_for_wishes.state

    await tg.send(GUEST, "A book")
    assert await tg.state(GUEST) is None
    assert await member_ids(session, ROOM) == {OWNER, GUEST}
    assert await wish_of(session, GUEST, ROOM) == "A book"
    assert f"room_menu_{ROOM}" in tg.callback_data(GUEST)


async def test_non_numeric_room_number_keeps_state(tg, session):
    await _setup(session)
    await tg.click(GUEST, "menu_join_room")
    await tg.send(GUEST, "abc")
    assert await tg.state(GUEST) == JoinRoom.waiting_for_room_number.state


async def test_unknown_room_number_keeps_state(tg, session):
    await _setup(session)
    await tg.click(GUEST, "menu_join_room")
    await tg.send(GUEST, "111111")
    assert await tg.state(GUEST) == JoinRoom.waiting_for_room_number.state
    assert await member_ids(session, ROOM) == {OWNER}


async def test_closed_room_cannot_be_joined_by_number(tg, session):
    await _setup(session, is_closed=True)
    await tg.click(GUEST, "menu_join_room")
    await tg.send(GUEST, str(ROOM))
    assert await tg.state(GUEST) != JoinRoom.waiting_for_wishes.state
    assert await member_ids(session, ROOM) == {OWNER}


async def test_already_member_entering_number(tg, session):
    await _setup(session)
    await tg.click(OWNER, "menu_join_room")
    await tg.send(OWNER, str(ROOM))
    assert await tg.state(OWNER) is None
    assert await member_ids(session, ROOM) == {OWNER}


async def test_non_text_message_while_waiting_for_number(tg, session):
    await _setup(session)
    await tg.click(GUEST, "menu_join_room")
    await tg.send_sticker(GUEST)
    assert await tg.state(GUEST) == JoinRoom.waiting_for_room_number.state


async def test_too_long_wish_on_join_is_rejected(tg, session):
    await _setup(session)
    await tg.click(GUEST, "menu_join_room")
    await tg.send(GUEST, str(ROOM))
    await tg.send(GUEST, "w" * 300)
    assert await tg.state(GUEST) == JoinRoom.waiting_for_wishes.state


async def test_join_by_invitation_link(tg, session):
    await _setup(session)
    await tg.send(GUEST, f"/start room_{ROOM}")
    assert f"room_invite_{ROOM}" in tg.callback_data(GUEST)

    await tg.click(GUEST, f"room_invite_{ROOM}")
    assert await tg.state(GUEST) == JoinRoom.waiting_for_wishes.state

    await tg.send(GUEST, "Chocolate")
    assert await member_ids(session, ROOM) == {OWNER, GUEST}
    assert await wish_of(session, GUEST, ROOM) == "Chocolate"


async def test_invitation_to_closed_room(tg, session):
    await _setup(session, is_closed=True)
    await tg.click(GUEST, f"room_invite_{ROOM}")
    assert await tg.state(GUEST) is None
    assert await member_ids(session, ROOM) == {OWNER}


async def test_invitation_when_already_member(tg, session):
    await _setup(session)
    await tg.click(OWNER, f"room_invite_{ROOM}")
    assert await tg.state(OWNER) is None


async def test_invitation_welcome_after_language_selection(tg, session):
    """New user follows link -> chooses language -> 'continue' leads to the invitation."""
    await _setup(session)
    await tg.click(GUEST, f"slct_lang_eng_f_inv_wlc_msg_{ROOM}")
    continue_cb = tg.callback_data(GUEST)
    assert continue_cb == [f"inv_wlc_msg_{ROOM}"]
    await tg.click(GUEST, continue_cb[0])
    assert f"room_invite_{ROOM}" in tg.callback_data(GUEST)


async def test_room_deleted_between_number_and_wish(tg, session):
    await _setup(session)
    await tg.click(GUEST, "menu_join_room")
    await tg.send(GUEST, str(ROOM))
    from app.core.database.repo.rooms import RoomRepo
    await RoomRepo(session).delete(ROOM)
    await tg.send(GUEST, "A book")
    assert await tg.state(GUEST) is None
