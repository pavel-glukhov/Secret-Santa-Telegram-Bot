"""
What the user sees when input is not what the bot expects: non-text messages,
too long texts, buttons of rooms that are gone, broken invitation links.
"""
from app.bot.states.profiles_states import ChangeUserName
from app.bot.states.rooms_states import DeleteRoom
from app.bot.validation import FIRST_NAME_MAX_LENGTH, LAST_NAME_MAX_LENGTH
from tests.factories import get_room, get_user, make_room, make_user

OWNER = 1001
MEMBER = 2002
ROOM = 345678

TEXT_EXPECTED = "Please send a text message."
ROOM_UNAVAILABLE = "This room is not available"
ROOM_NOT_EXIST = "The room you entered does not exist, or the game is over."


async def _setup(session, **room_fields):
    await make_user(session, OWNER, language="eng", first_name="Old", last_name="Name")
    await make_user(session, MEMBER, language="eng")
    await make_room(session, owner_id=OWNER, number=ROOM, members=(MEMBER,), **room_fields)


# --- non-text input -----------------------------------------------------------

async def test_sticker_in_text_state_gets_hint_and_keeps_state(tg, session):
    await _setup(session)
    await tg.click(OWNER, f"room_delete_{ROOM}")
    await tg.send_sticker(OWNER)
    assert tg.last_text(OWNER) == TEXT_EXPECTED
    assert await tg.state(OWNER) == DeleteRoom.waiting_conformation.state
    await tg.send(OWNER, "confirm")
    assert await get_room(session, ROOM) is None


async def test_sticker_outside_any_state_gets_no_answer(tg, session):
    await _setup(session)
    await tg.send_sticker(OWNER)
    assert tg.messages(OWNER) == []


# --- too long text --------------------------------------------------------------

async def test_too_long_first_name_tells_limit_and_waits_for_another(tg, session):
    await _setup(session)
    await tg.click(OWNER, "profile_edit_name")
    await tg.send(OWNER, "N" * (FIRST_NAME_MAX_LENGTH + 1))
    assert str(FIRST_NAME_MAX_LENGTH) in tg.last_text(OWNER)
    assert await tg.state(OWNER) == ChangeUserName.waiting_for_first_name.state

    await tg.send(OWNER, "Ivan")
    await tg.send(OWNER, "Petrov")
    user = await get_user(session, OWNER)
    assert (user.first_name, user.last_name) == ("Ivan", "Petrov")


async def test_too_long_last_name_is_rejected(tg, session):
    await _setup(session)
    await tg.click(OWNER, "profile_edit_name")
    await tg.send(OWNER, "Ivan")
    await tg.send(OWNER, "P" * (LAST_NAME_MAX_LENGTH + 1))
    assert str(LAST_NAME_MAX_LENGTH) in tg.last_text(OWNER)
    assert await tg.state(OWNER) == ChangeUserName.waiting_for_last_name.state
    user = await get_user(session, OWNER)
    assert (user.first_name, user.last_name) == ("Old", "Name")


# --- buttons of unavailable rooms -------------------------------------------------

async def test_button_of_deleted_room_explains_and_leads_to_main_menu(tg, session):
    await _setup(session)
    await tg.click(MEMBER, "room_menu_999999")
    assert ROOM_UNAVAILABLE in tg.last_text(MEMBER)
    assert tg.callback_data(MEMBER) == ["root_menu"]


async def test_owner_button_pressed_by_member_is_refused_with_message(tg, session):
    await _setup(session)
    await tg.click(MEMBER, f"room_delete_{ROOM}")
    assert ROOM_UNAVAILABLE in tg.last_text(MEMBER)
    assert await get_room(session, ROOM) is not None


# --- invitation links ---------------------------------------------------------------

async def test_invitation_to_missing_room_says_so(tg, session):
    await make_user(session, MEMBER, language="eng")
    await tg.send(MEMBER, "/start room_999999")
    assert tg.last_text(MEMBER) == ROOM_NOT_EXIST
    assert tg.callback_data(MEMBER) == ["root_menu"]


async def test_invitation_to_closed_room_says_so(tg, session):
    await make_user(session, OWNER, language="eng")
    await make_room(session, owner_id=OWNER, number=ROOM, is_closed=True)
    await make_user(session, MEMBER, language="eng")
    await tg.send(MEMBER, f"/start room_{ROOM}")
    assert tg.last_text(MEMBER) == ROOM_NOT_EXIST


async def test_malformed_invitation_opens_main_menu(tg, session):
    await make_user(session, MEMBER, language="eng")
    await tg.send(MEMBER, "/start room_12ab")
    assert "menu_join_room" in tg.callback_data(MEMBER)
