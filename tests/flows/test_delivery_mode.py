"""Gifts sent by post or handed over in person: chosen by the owner, used everywhere."""
from datetime import datetime, timedelta

from sqlalchemy import select

from app.bot.communication.result_mailing import send_result_of_game
from app.bot.languages.loader import language_return_dataclass
from app.bot.states.rooms_states import CreateRoom
from app.core.config.app_config import load_config
from app.core.database.models import DELIVERY_IN_PERSON, DELIVERY_MAIL, Room
from app.core.encryption import CryptData
from app.core.redis import get_redis_client
from tests.factories import get_room, make_room, make_user

OWNER, B, C, GUEST = 1001, 2002, 3003, 4004
ROOM = 790777
ADDRESS, PHONE = "Abay avenue 10", "+77001112233"


async def _eng():
    return await language_return_dataclass(get_redis_client(), "eng")


async def _rooms(session):
    session.expire_all()
    return list((await session.execute(select(Room))).scalars().all())


async def _room_of_three(session, delivery_mode, with_contacts=False):
    crypt = CryptData(load_config().encryption.key)
    contacts = dict(encrypted_address=crypt.encrypt(ADDRESS), encrypted_number=crypt.encrypt(PHONE)) \
        if with_contacts else {}
    for uid in (OWNER, B, C):
        await make_user(session, uid, language="eng", **contacts)
    await make_room(session, owner_id=OWNER, number=ROOM, name="Family", budget="100",
                    members=(B, C), delivery_mode=delivery_mode)


async def _until_delivery_step(tg, session):
    await make_user(session, OWNER, language="eng")
    await tg.click(OWNER, "menu_create_new_room")
    await tg.send(OWNER, "Office")
    await tg.send(OWNER, "5000 ₸")



async def test_room_created_for_gifts_handed_over_in_person(tg, session):
    await _until_delivery_step(tg, session)
    await tg.click(OWNER, "create_delivery_in_person")
    await tg.click(OWNER, "create_owner_plays")
    await tg.send(OWNER, "Tea")

    rooms = await _rooms(session)
    assert len(rooms) == 1 and rooms[0].delivery_mode == DELIVERY_IN_PERSON
    lang = await _eng()
    assert tg.last_text(OWNER) == lang.messages.rooms_menu.create_new_room.create_new_room_additional_msg_in_person


async def test_room_created_for_gifts_by_post(tg, session):
    await _until_delivery_step(tg, session)
    await tg.click(OWNER, "create_delivery_mail")
    await tg.click(OWNER, "create_owner_plays")
    await tg.send(OWNER, "Tea")
    assert (await _rooms(session))[0].delivery_mode == DELIVERY_MAIL


async def test_text_or_unknown_mode_keeps_the_delivery_step(tg, session):
    await _until_delivery_step(tg, session)
    await tg.send(OWNER, "by post, please")
    await tg.click(OWNER, "create_delivery_drone")

    assert await tg.state(OWNER) == CreateRoom.waiting_for_delivery_mode.state
    assert await _rooms(session) == []


async def test_flow_started_before_the_mode_existed_sends_gifts_by_post(tg, session):
    await make_user(session, OWNER, language="eng")
    ctx = tg._ctx(OWNER)
    await ctx.set_state(CreateRoom.waiting_for_room_wishes)
    await ctx.set_data({"room_name": "Old flow", "room_budget": "100"})

    await tg.send(OWNER, "Socks")

    rooms = await _rooms(session)
    assert len(rooms) == 1 and rooms[0].delivery_mode == DELIVERY_MAIL



async def test_owner_switches_the_room_to_gifts_in_person(tg, session):
    await _room_of_three(session, DELIVERY_MAIL)
    await tg.click(OWNER, f"room_config_{ROOM}")
    assert f"room_change-delivery_{ROOM}" in tg.callback_data(OWNER)

    await tg.click(OWNER, f"room_change-delivery_{ROOM}")
    await tg.click(OWNER, f"room_delivery-in-person_{ROOM}")

    assert (await get_room(session, ROOM)).delivery_mode == DELIVERY_IN_PERSON
    await tg.click(OWNER, f"room_menu_{ROOM}")
    assert (await _eng()).messages.rooms_menu.main.delivery_in_person_line in tg.last_text(OWNER)


async def test_member_cannot_change_the_delivery_mode(tg, session):
    await _room_of_three(session, DELIVERY_MAIL)
    await tg.click(B, f"room_delivery-in-person_{ROOM}")
    assert (await get_room(session, ROOM)).delivery_mode == DELIVERY_MAIL


async def test_delivery_mode_cannot_change_after_the_draw(tg, session):
    await _room_of_three(session, DELIVERY_MAIL)
    await send_result_of_game(room_number=ROOM)

    await tg.click(OWNER, f"room_delivery-in-person_{ROOM}")

    assert (await get_room(session, ROOM)).delivery_mode == DELIVERY_MAIL
    assert tg.last_text(OWNER) == (await _eng()).messages.rooms_menu.change_delivery.locked



async def test_result_for_gifts_in_person_has_no_address_or_phone(tg, session):
    await _room_of_three(session, DELIVERY_IN_PERSON, with_contacts=True)
    await send_result_of_game(room_number=ROOM)
    for uid in (OWNER, B, C):
        text = tg.messages(uid)[0].text
        assert "handed over in person" in text
        assert ADDRESS not in text and PHONE not in text


async def test_result_for_gifts_by_post_has_the_address_and_phone(tg, session):
    await _room_of_three(session, DELIVERY_MAIL, with_contacts=True)
    await send_result_of_game(room_number=ROOM)
    text = tg.messages(B)[0].text
    assert ADDRESS in text and PHONE in text


async def test_closed_room_shows_only_the_name_for_gifts_in_person(tg, session):
    await _room_of_three(session, DELIVERY_IN_PERSON, with_contacts=True)
    await send_result_of_game(room_number=ROOM)

    await tg.click(B, f"room_menu_{ROOM}")

    text = tg.last_text(B)
    assert "<b>Name</b>" in text
    assert "<b>Address</b>" not in text and ADDRESS not in text



async def test_joining_a_room_with_gifts_in_person_says_no_address_is_needed(tg, session):
    await _room_of_three(session, DELIVERY_IN_PERSON)
    await make_user(session, GUEST, language="eng")
    await tg.click(GUEST, f"room_invite_{ROOM}")
    await tg.send(GUEST, "Tea")
    assert "no address or phone is needed" in tg.last_text(GUEST)


async def test_no_profile_reminder_when_every_open_room_hands_gifts_over_in_person(tg, session):
    await _room_of_three(session, DELIVERY_IN_PERSON)
    await tg.click(B, "root_menu")
    assert not tg.last_text(B).startswith((await _eng()).messages.main_menu.menu_reminder)


async def test_profile_reminder_when_an_open_room_sends_gifts_by_post(tg, session):
    await _room_of_three(session, DELIVERY_IN_PERSON)
    await make_room(session, owner_id=C, number=ROOM + 1, members=(B,), delivery_mode=DELIVERY_MAIL)
    await tg.click(B, "root_menu")
    assert tg.last_text(B).startswith((await _eng()).messages.main_menu.menu_reminder)


async def test_draw_notice_for_gifts_in_person_asks_only_for_wishes(tg, session):
    await _room_of_three(session, DELIVERY_IN_PERSON)
    await tg.click(OWNER, f"room_change-game-dt_{ROOM}")
    await tg.send(OWNER, (datetime.now() + timedelta(days=3)).strftime("%Y-%m-%d %H:%M"))

    text = tg.last_text(B)
    assert "The draw is scheduled" in text and "check that the room has your wishes" in text
    assert "address" not in text
