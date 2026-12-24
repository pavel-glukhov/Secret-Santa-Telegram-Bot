"""The owner hears about members joining and leaving, sees who is ready and can remove a member."""
from app.bot.communication.result_mailing import send_result_of_game
from app.core.config.app_config import load_config
from app.core.database.models import DELIVERY_IN_PERSON
from app.core.encryption import CryptData
from tests.factories import get_room, make_room, make_user, member_ids, wish_of

OWNER, B, C, GUEST = 1001, 2002, 3003, 4004
ROOM = 790888


async def _room(session, delivery_mode="mail", wishes=None, contacts_of=(), **room_fields):
    crypt = CryptData(load_config().encryption.key)
    for uid, name in ((OWNER, "Olga"), (B, "Boris"), (C, "Chloe")):
        contacts = dict(encrypted_address=crypt.encrypt("Abay 1"), encrypted_number=crypt.encrypt("+77001112233")) \
            if uid in contacts_of else {}
        await make_user(session, uid, language="eng", first_name=name, last_name=None, username=None, **contacts)
    await make_room(session, owner_id=OWNER, number=ROOM, name="Family", members=(B, C),
                    delivery_mode=delivery_mode, wishes=wishes or {}, **room_fields)


def _line_of(text, name):
    return next(line for line in text.split("\n") if name in line)


async def test_owner_hears_that_a_member_joined(tg, session):
    await _room(session)
    await make_user(session, GUEST, language="eng", first_name="Gleb", last_name=None, username=None)

    await tg.click(GUEST, f"room_invite_{ROOM}")
    await tg.send(GUEST, "Tea")

    notice = tg.last_text(OWNER)
    assert "New player" in notice and "Gleb" in notice and "Players now: 4." in notice
    assert f"room_menu_{ROOM}" in tg.callback_data(OWNER)


async def test_owner_hears_that_a_member_left(tg, session):
    await _room(session)
    await tg.click(B, f"room_exit_{ROOM}")
    notice = tg.last_text(OWNER)
    assert "Boris" in notice and "has left" in notice and "Players now: 2." in notice


async def test_joining_a_room_whose_owner_deleted_the_account(tg, session):
    await _room(session)
    await make_user(session, GUEST, language="eng")
    room = await get_room(session, ROOM)
    room.owner_id = None
    await session.commit()

    await tg.click(GUEST, f"room_invite_{ROOM}")
    await tg.send(GUEST, "Tea")

    assert GUEST in await member_ids(session, ROOM)


async def test_member_list_shows_who_is_ready_for_gifts_by_post(tg, session):
    await _room(session, wishes={OWNER: "Tea", B: "Socks", C: "Books"}, contacts_of=(OWNER, B))

    await tg.click(OWNER, f"room_member-list_{ROOM}")

    text = tg.last_text(OWNER)
    assert "✅ 👑" in _line_of(text, "Olga")
    assert "✅" in _line_of(text, "Boris")
    assert "⚠️" in _line_of(text, "Chloe"), "no address and phone"
    assert "address or phone missing" in text


async def test_member_list_needs_only_wishes_for_gifts_in_person(tg, session):
    await _room(session, delivery_mode=DELIVERY_IN_PERSON, wishes={B: "Socks"})
    await tg.click(OWNER, f"room_member-list_{ROOM}")
    text = tg.last_text(OWNER)
    assert "✅" in _line_of(text, "Boris") and "⚠️" in _line_of(text, "Chloe")
    assert "no wishes yet" in text


async def test_owner_removes_a_member_after_confirming(tg, session):
    await _room(session, wishes={B: "Socks"})
    await tg.click(OWNER, f"room_member-list_{ROOM}")
    await tg.click(OWNER, f"room_remove-member_{ROOM}")
    assert f"room_kick-{B}_{ROOM}" in tg.callback_data(OWNER)
    assert f"room_kick-{OWNER}_{ROOM}" not in tg.callback_data(OWNER)

    await tg.click(OWNER, f"room_kick-{B}_{ROOM}")
    assert B in await member_ids(session, ROOM), "nothing happens before the confirmation"

    await tg.click(OWNER, f"room_kick-yes-{B}_{ROOM}")

    assert await member_ids(session, ROOM) == {OWNER, C}
    assert await wish_of(session, B, ROOM) is None
    assert "removed you" in tg.last_text(B)
    assert "no longer" in tg.last_text(OWNER)


async def test_member_cannot_remove_anyone(tg, session):
    await _room(session)
    await tg.click(B, f"room_kick-yes-{C}_{ROOM}")
    assert await member_ids(session, ROOM) == {OWNER, B, C}


async def test_owner_cannot_remove_themselves(tg, session):
    await _room(session)
    await tg.click(OWNER, f"room_kick-yes-{OWNER}_{ROOM}")
    assert OWNER in await member_ids(session, ROOM)


async def test_nobody_is_removed_after_the_draw(tg, session):
    await _room(session)
    await send_result_of_game(room_number=ROOM)
    await tg.click(OWNER, f"room_kick-yes-{B}_{ROOM}")
    assert await member_ids(session, ROOM) == {OWNER, B, C}


async def test_no_remove_button_when_the_owner_is_alone(tg, session):
    await make_user(session, OWNER, language="eng")
    await make_room(session, owner_id=OWNER, number=ROOM)
    await tg.click(OWNER, f"room_member-list_{ROOM}")
    assert f"room_remove-member_{ROOM}" not in tg.callback_data(OWNER)


async def test_remove_list_is_split_into_pages(tg, session):
    await make_user(session, OWNER, language="eng")
    others = tuple(5000 + n for n in range(12))
    for uid in others:
        await make_user(session, uid, language="eng")
    await make_room(session, owner_id=OWNER, number=ROOM, members=others)

    await tg.click(OWNER, f"room_remove-member_{ROOM}")
    first = [d for d in tg.callback_data(OWNER) if d.startswith("room_kick-")]
    assert len(first) == 10 and f"room_remove-member-p2_{ROOM}" in tg.callback_data(OWNER)

    await tg.click(OWNER, f"room_remove-member-p2_{ROOM}")
    second = [d for d in tg.callback_data(OWNER) if d.startswith("room_kick-")]
    assert len(second) == 2 and not set(first) & set(second)
