"""The PIN of a room and the limit of guesses: numbers and PINs, by the menu, a link or a forged button."""
import asyncio
import re

import pytest

from app.bot.states.rooms_states import JoinRoom, SetRoomPin
from app.core.database.repo.settings import JOIN_ATTEMPTS, JOIN_PAUSE, PIN_ENABLED, SettingsRepo
from app.core.redis import get_redis_client
from app.services.join_attempts import KEY
from app.services.room_pin import pin_of, set_pin
from tests.factories import get_room, make_room, make_user, member_ids, wish_of

OWNER, GUEST, OTHER = 1001, 2002, 2003
ROOM, OPEN_ROOM = 345678, 345679
PIN = "0427"
LINK_RE = re.compile(r"start=(room_\d+(?:_[0-9a-f]{16})?)")


@pytest.fixture
async def room(tg, session):
    """A room with a PIN, a room without one; the administrator allows PINs."""
    for user_id in (OWNER, GUEST, OTHER):
        await make_user(session, user_id, language="eng")
    await make_room(session, owner_id=OWNER, number=ROOM, name="Family", wishes={OWNER: "Socks"})
    await make_room(session, owner_id=OWNER, number=OPEN_ROOM, name="Office")
    await SettingsRepo(session).set(PIN_ENABLED, 1)
    await set_pin(session, ROOM, PIN)


async def key(session) -> str:
    return (await get_room(session, ROOM)).join_key


async def by_number(tg, user_id, number=ROOM):
    await tg.click(user_id, "menu_join_room")
    await tg.send(user_id, str(number))


# --- entering ---------------------------------------------------------------


async def test_the_number_asks_for_the_pin(tg, session, room):
    await by_number(tg, GUEST)
    assert await tg.state(GUEST) == JoinRoom.waiting_for_pin.state
    assert "Family" not in tg.last_text(GUEST)

    await tg.send(GUEST, "1111")
    assert "Attempts left: 4" in tg.last_text(GUEST)
    await tg.send(GUEST, "my pin")
    assert "4 to 8 digits" in tg.last_text(GUEST), "not an attempt"
    await tg.send(GUEST, PIN)
    assert await tg.state(GUEST) == JoinRoom.waiting_for_wishes.state
    assert await member_ids(session, ROOM) == {OWNER}

    await tg.send(GUEST, "A book")
    assert await member_ids(session, ROOM) == {OWNER, GUEST}
    assert await wish_of(session, GUEST, ROOM) == "A book"


async def test_the_link_with_the_key_lets_in_at_once(tg, session, room):
    await tg.send(GUEST, f"/start room_{ROOM}_{await key(session)}")
    assert "Family" in tg.last_text(GUEST)
    await tg.click(GUEST, tg.callback_data(GUEST)[0])
    assert await tg.state(GUEST) == JoinRoom.waiting_for_wishes.state
    await tg.send(GUEST, "A book")
    assert GUEST in await member_ids(session, ROOM)


async def test_a_new_user_keeps_the_key_through_the_choice_of_the_language(tg, session, room):
    new = 3003
    await tg.send(new, f"/start room_{ROOM}_{await key(session)}")
    await tg.click(new, next(data for data in tg.callback_data(new) if data.startswith("slct_lang_eng")))
    await tg.click(new, tg.callback_data(new)[0])
    assert "Family" in tg.last_text(new)
    await tg.click(new, tg.callback_data(new)[0])
    assert await tg.state(new) == JoinRoom.waiting_for_wishes.state


@pytest.mark.parametrize("suffix", ["", "_0123456789abcdef"])
async def test_a_link_without_the_right_key_asks_for_the_pin(tg, session, room, suffix):
    await tg.send(GUEST, f"/start room_{ROOM}{suffix}")
    assert "PIN" in tg.last_text(GUEST) and "Family" not in tg.last_text(GUEST)
    await tg.click(GUEST, f"room_invite_{ROOM}{suffix}")
    assert await tg.state(GUEST) == JoinRoom.waiting_for_pin.state
    await tg.send(GUEST, "A book")
    assert await member_ids(session, ROOM) == {OWNER}


async def test_a_pin_set_while_the_guest_writes_the_wish_is_asked(tg, session, room):
    await by_number(tg, GUEST, OPEN_ROOM)
    assert await tg.state(GUEST) == JoinRoom.waiting_for_wishes.state
    await set_pin(session, OPEN_ROOM, "5555")
    await tg.send(GUEST, "A book")
    assert await tg.state(GUEST) == JoinRoom.waiting_for_pin.state
    assert GUEST not in await member_ids(session, OPEN_ROOM)
    await tg.send(GUEST, "5555")
    await tg.send(GUEST, "A book")
    assert GUEST in await member_ids(session, OPEN_ROOM)


async def test_a_pin_changed_while_the_guest_writes_the_wish_is_asked_again(tg, session, room):
    await by_number(tg, GUEST)
    await tg.send(GUEST, PIN)
    await set_pin(session, ROOM, "99999999")
    await tg.send(GUEST, "A book")
    assert await tg.state(GUEST) == JoinRoom.waiting_for_pin.state
    assert await member_ids(session, ROOM) == {OWNER}


async def test_a_member_is_not_asked_for_the_pin(tg, session, room):
    await tg.click(OWNER, f"room_invite_{ROOM}")
    assert "already in this room" in tg.last_text(OWNER)
    await tg.click(OWNER, f"room_menu_{ROOM}")
    assert PIN in tg.last_text(OWNER)


# --- guessing ---------------------------------------------------------------


async def test_five_wrong_pins_then_an_hour_of_pause(tg, session, room):
    await by_number(tg, GUEST)
    for _ in range(5):
        await tg.send(GUEST, "1111")
    assert "60 min" in tg.last_text(GUEST) and await tg.state(GUEST) is None

    await tg.click(GUEST, "menu_join_room")
    assert "60 min" in tg.last_text(GUEST) and await tg.state(GUEST) is None
    # the other rooms are closed for the guesser as well, by a link and by a forged button
    await tg.send(GUEST, f"/start room_{OPEN_ROOM}")
    assert "60 min" in tg.last_text(GUEST) and "Office" not in tg.last_text(GUEST)
    await tg.click(GUEST, f"room_invite_{OPEN_ROOM}")
    assert await tg.state(GUEST) is None
    # but not for anybody else
    await by_number(tg, OTHER, OPEN_ROOM)
    assert await tg.state(OTHER) == JoinRoom.waiting_for_wishes.state


async def test_the_right_pin_does_not_help_during_the_pause(tg, session, room):
    await by_number(tg, GUEST)
    await tg.send(GUEST, "1111")
    get_redis_client().set(KEY.format(GUEST), 5, ex=600)
    await tg.send(GUEST, PIN)
    assert "10 min" in tg.last_text(GUEST) and await tg.state(GUEST) is None


async def test_the_personal_link_works_during_the_pause(tg, session, room):
    get_redis_client().set(KEY.format(GUEST), 5, ex=600)
    await tg.send(GUEST, f"/start room_{ROOM}_{await key(session)}")
    await tg.click(GUEST, tg.callback_data(GUEST)[0])
    assert await tg.state(GUEST) == JoinRoom.waiting_for_wishes.state


async def test_numbers_are_limited_without_any_pin(tg, session, room):
    """In the menu, by links and by buttons together, also when the administrator has not turned PINs on."""
    await SettingsRepo(session).set(PIN_ENABLED, 0)
    await tg.click(GUEST, "menu_join_room")
    await tg.send(GUEST, "111111")
    await tg.send(GUEST, "111112")
    await tg.send(GUEST, "/start room_111113")
    await tg.click(GUEST, "room_invite_111114")
    await tg.click(GUEST, "inv_wlc_msg_111115")
    assert "60 min" in tg.last_text(GUEST)
    await by_number(tg, GUEST, OPEN_ROOM)
    assert await tg.state(GUEST) is None


async def test_a_room_of_ones_own_does_not_reset_the_mistakes(tg, session, room):
    await tg.click(GUEST, "menu_join_room")
    for number in range(111111, 111115):
        await tg.send(GUEST, str(number))
    await tg.send(GUEST, str(OPEN_ROOM))
    assert await tg.state(GUEST) == JoinRoom.waiting_for_wishes.state, "the right number is not a mistake"
    await tg.click(GUEST, "cancel")
    await by_number(tg, GUEST, 111116)
    assert "60 min" in tg.last_text(GUEST)


async def test_messages_sent_at_once_do_not_get_past_the_limit(tg, session, room):
    await by_number(tg, GUEST)
    tried = []

    def count(room, pin):
        tried.append(pin)
        return False

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("app.bot.handlers.rooms.subscribe.is_pin_of", count)
        await asyncio.gather(*(tg.send(GUEST, str(1000 + i)) for i in range(20)))
    assert len(tried) <= 5


async def test_the_administrator_sets_the_limit_and_the_pause(tg, session, room):
    await SettingsRepo(session).set(JOIN_ATTEMPTS, 3)
    await SettingsRepo(session).set(JOIN_PAUSE, 15)
    await tg.click(GUEST, "menu_join_room")
    for number in range(111111, 111114):
        assert await tg.state(GUEST) == JoinRoom.waiting_for_room_number.state
        await tg.send(GUEST, str(number))
    assert "15 min" in tg.last_text(GUEST)

    get_redis_client().delete(KEY.format(GUEST))  # as when the pause is over
    await by_number(tg, GUEST, OPEN_ROOM)
    assert await tg.state(GUEST) == JoinRoom.waiting_for_wishes.state


async def test_a_pause_without_an_end_gets_one(tg, session, room):
    """The bot was stopped between counting the attempt and setting its expiry."""
    get_redis_client().set(KEY.format(GUEST), 5)
    await tg.click(GUEST, "menu_join_room")
    assert "60 min" in tg.last_text(GUEST)
    assert 0 < get_redis_client().ttl(KEY.format(GUEST)) <= 3600


# --- the owner --------------------------------------------------------------


async def test_the_owner_sets_changes_and_removes_the_pin(tg, session, room):
    await tg.click(OWNER, f"room_config_{OPEN_ROOM}")
    assert f"room_pin_{OPEN_ROOM}" in tg.callback_data(OWNER)
    await tg.click(OWNER, f"room_pin_{OPEN_ROOM}")
    assert await tg.state(OWNER) == SetRoomPin.waiting_for_pin.state
    for wrong in ("123", "123456789", "12a4", "١٢٣٤"):
        await tg.send(OWNER, wrong)
        assert await tg.state(OWNER) == SetRoomPin.waiting_for_pin.state, wrong
    await tg.send(OWNER, "0012")
    stored = await get_room(session, OPEN_ROOM)
    assert pin_of(stored) == "0012" and b"0012" not in stored.encrypted_pin
    first = LINK_RE.search(tg.last_text(OWNER)).group(1)
    assert first == f"room_{OPEN_ROOM}_{stored.join_key}"

    await tg.click(OWNER, f"room_pin_{OPEN_ROOM}")
    assert "0012" in tg.last_text(OWNER)
    await tg.click(OWNER, f"room_pin-change_{OPEN_ROOM}")
    await tg.send(OWNER, "7777")
    await tg.send(GUEST, f"/start {first}")
    assert "PIN" in tg.last_text(GUEST), "the former link asks for the PIN"

    await tg.click(OWNER, f"room_pin-remove_{OPEN_ROOM}")
    stored = await get_room(session, OPEN_ROOM)
    assert not stored.has_pin and stored.join_key is None
    await tg.send(GUEST, f"/start {first}")
    assert "Office" in tg.last_text(GUEST), "without a PIN every link works"


async def test_only_the_owner_touches_the_pin(tg, session, room):
    before = await key(session)
    for action in ("pin", "pin-change", "pin-remove"):
        await tg.click(GUEST, f"room_{action}_{ROOM}")
        assert await tg.state(GUEST) is None
    assert await key(session) == before and PIN not in tg.rendered_texts(GUEST)


async def test_the_administrator_turns_pins_off(tg, session, room):
    await tg.click(OWNER, f"room_pin_{OPEN_ROOM}")
    await SettingsRepo(session).set(PIN_ENABLED, 0)
    await tg.send(OWNER, "1234")
    assert not (await get_room(session, OPEN_ROOM)).has_pin

    await tg.click(OWNER, f"room_config_{OPEN_ROOM}")
    assert f"room_pin_{OPEN_ROOM}" not in tg.callback_data(OWNER)
    await tg.click(OWNER, f"room_pin-change_{OPEN_ROOM}")
    assert await tg.state(OWNER) is None

    # the room that has a PIN stays closed; its owner may remove the PIN, not change it
    await by_number(tg, GUEST)
    assert await tg.state(GUEST) == JoinRoom.waiting_for_pin.state
    await tg.click(OWNER, f"room_pin_{ROOM}")
    assert f"room_pin-remove_{ROOM}" in tg.callback_data(OWNER)
    assert f"room_pin-change_{ROOM}" not in tg.callback_data(OWNER)


async def test_every_invitation_carries_the_key(tg, session, room):
    link = f"room_{ROOM}_{await key(session)}"
    await tg.click(OWNER, f"room_menu_{ROOM}")
    menu = tg.last_message(OWNER)
    assert link in menu.text and link in str(menu.reply_markup)
    await tg.click(OWNER, f"room_qr_{ROOM}")
    (photo,) = [r for r in tg.api.requests if type(r).__name__ == "SendPhoto"]
    assert link in photo.caption


@pytest.mark.parametrize("number", [ROOM, OPEN_ROOM])
async def test_the_owner_is_told_that_the_invitation_lets_in_automatically(tg, session, room, number):
    """Wherever the link, the QR code or the card is given out, with a PIN and without one."""
    warning = "into the room automatically"
    await tg.click(OWNER, f"room_menu_{number}")
    assert warning in tg.last_text(OWNER)
    await tg.click(OWNER, f"room_group_{number}")
    assert "enter the room automatically" in tg.last_text(OWNER)
    await tg.click(OWNER, f"room_pin-change_{number}")
    await tg.send(OWNER, "2468")
    assert warning in tg.last_text(OWNER)
    await tg.click(OWNER, f"room_qr_{number}")
    (photo,) = [r for r in tg.api.requests if type(r).__name__ == "SendPhoto"]
    assert warning in photo.caption

    await tg.send(GUEST, f"/start room_{OPEN_ROOM}")
    assert warning not in tg.rendered_texts(GUEST)


async def test_a_pin_encrypted_with_another_key_lets_nobody_in(tg, session, room):
    stored = await get_room(session, ROOM)
    stored.encrypted_pin = b"not a token"
    await session.commit()
    await by_number(tg, GUEST)
    await tg.send(GUEST, PIN)
    assert await tg.state(GUEST) == JoinRoom.waiting_for_pin.state
    await tg.click(OWNER, f"room_menu_{ROOM}")
    assert "PIN" in tg.last_text(OWNER)


async def test_the_pin_is_not_in_the_log(tg, session, room, caplog):
    caplog.set_level("DEBUG")
    await tg.click(OWNER, f"room_pin-change_{ROOM}")
    await tg.send(OWNER, "31415926")
    await by_number(tg, GUEST)
    await tg.send(GUEST, "27182818")
    ours = " ".join(record.getMessage() for record in caplog.records if record.name.startswith("app."))
    assert "31415926" not in ours and "27182818" not in ours and await key(session) not in ours
