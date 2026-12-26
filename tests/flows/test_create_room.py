"""CreateRoom FSM: name -> budget -> delivery mode -> wishes."""
import pytest
from sqlalchemy import select

from app.bot.states.rooms_states import CreateRoom
from app.core.database.models import Room
from tests.factories import make_room, make_user, member_ids, wish_of

OWNER = 1001


async def _rooms(session):
    session.expire_all()
    return list((await session.execute(select(Room))).scalars().all())


async def _start_creation(tg, session):
    await make_user(session, OWNER, language="eng")
    await tg.click(OWNER, "menu_create_new_room")


async def test_full_creation_flow(tg, session):
    await _start_creation(tg, session)
    assert await tg.state(OWNER) == CreateRoom.waiting_for_room_name.state

    await tg.send(OWNER, "Office party")
    assert await tg.state(OWNER) == CreateRoom.waiting_for_room_budget.state

    await tg.send(OWNER, "5000 KZT")
    assert await tg.state(OWNER) == CreateRoom.waiting_for_delivery_mode.state

    await tg.click(OWNER, "create_delivery_mail")
    assert await tg.state(OWNER) == CreateRoom.waiting_for_owner_plays.state

    await tg.click(OWNER, "create_owner_plays")
    assert await tg.state(OWNER) == CreateRoom.waiting_for_room_wishes.state

    await tg.send(OWNER, "Board games")
    assert await tg.state(OWNER) is None

    rooms = await _rooms(session)
    assert len(rooms) == 1
    room = rooms[0]
    assert (room.name, room.budget, room.owner_id) == ("Office party", "5000 KZT", OWNER)
    assert 100000 <= room.number <= 999999
    assert room.is_closed is False
    assert await member_ids(session, room.number) == {OWNER}
    assert await wish_of(session, OWNER, room.number) == "Board games"
    texts = "\n".join(m.text for m in tg.messages(OWNER))
    assert f"start=room_{room.number}" in texts, "invite link must be sent"
    assert "into the room automatically" in texts, "with the warning not to post it in public"


@pytest.mark.parametrize("language", ["eng", "ru", "kaz", "uk"])
async def test_creation_flow_in_every_language(tg, session, language):
    await make_user(session, OWNER, language=language)
    await tg.click(OWNER, "menu_create_new_room")
    await tg.send(OWNER, "Room")
    await tg.send(OWNER, "100")
    await tg.click(OWNER, "create_delivery_mail")
    await tg.click(OWNER, "create_owner_plays")
    await tg.send(OWNER, "Socks")
    rooms = await _rooms(session)
    assert len(rooms) == 1
    assert str(rooms[0].number) in "\n".join(m.text for m in tg.messages(OWNER))
    assert await tg.state(OWNER) is None


async def test_name_longer_than_16_is_rejected_and_state_kept(tg, session):
    await _start_creation(tg, session)
    await tg.send(OWNER, "x" * 17)
    assert await tg.state(OWNER) == CreateRoom.waiting_for_room_name.state
    await tg.send(OWNER, "x" * 16)
    assert await tg.state(OWNER) == CreateRoom.waiting_for_room_budget.state


async def test_budget_longer_than_16_is_rejected_and_state_kept(tg, session):
    await _start_creation(tg, session)
    await tg.send(OWNER, "Room")
    await tg.send(OWNER, "1" * 17)
    assert await tg.state(OWNER) == CreateRoom.waiting_for_room_budget.state
    await tg.send(OWNER, "1" * 16)
    assert await tg.state(OWNER) == CreateRoom.waiting_for_delivery_mode.state


async def test_too_long_wish_is_rejected_not_crashing(tg, session):
    """wishes_rooms.wish is VARCHAR(256)."""
    await _start_creation(tg, session)
    await tg.send(OWNER, "Room")
    await tg.send(OWNER, "100")
    await tg.click(OWNER, "create_delivery_mail")
    await tg.click(OWNER, "create_owner_plays")
    await tg.send(OWNER, "w" * 300)
    assert await _rooms(session) == []
    assert await tg.state(OWNER) == CreateRoom.waiting_for_room_wishes.state


async def test_non_text_message_while_waiting_for_name_does_not_crash(tg, session):
    await _start_creation(tg, session)
    await tg.send_sticker(OWNER)
    assert await tg.state(OWNER) == CreateRoom.waiting_for_room_name.state


async def test_non_text_message_while_waiting_for_budget_does_not_crash(tg, session):
    await _start_creation(tg, session)
    await tg.send(OWNER, "Room")
    await tg.send_sticker(OWNER)
    assert await tg.state(OWNER) == CreateRoom.waiting_for_room_budget.state


async def test_room_name_with_html_special_chars(tg, session):
    """Bot uses parse_mode=HTML, user input must be escaped when echoed back."""
    await _start_creation(tg, session)
    await tg.send(OWNER, "<Team> & co")
    await tg.send(OWNER, "<100$")
    await tg.click(OWNER, "create_delivery_mail")
    await tg.click(OWNER, "create_owner_plays")
    await tg.send(OWNER, "I <3 books")
    rooms = await _rooms(session)
    assert len(rooms) == 1 and rooms[0].name == "<Team> & co"
    assert tg.api.errors == []


async def test_limit_reached_does_not_enter_fsm(tg, session):
    await make_user(session, OWNER, language="eng")
    for n in range(3):
        await make_room(session, owner_id=OWNER, number=200000 + n)
    await tg.click(OWNER, "menu_create_new_room")
    assert await tg.state(OWNER) is None
    assert tg.callback_data(OWNER) == ["root_menu"]


async def test_room_can_be_created_when_the_other_games_are_finished(tg, session):
    await make_user(session, OWNER, language="eng")
    for n in range(3):
        await make_room(session, owner_id=OWNER, number=200000 + n, is_closed=True)
    await tg.click(OWNER, "menu_create_new_room")
    assert await tg.state(OWNER) == CreateRoom.waiting_for_room_name


async def test_cancel_during_creation(tg, session):
    await _start_creation(tg, session)
    await tg.send(OWNER, "Room")
    await tg.click(OWNER, "cancel")
    assert await tg.state(OWNER) is None
    assert await _rooms(session) == []
