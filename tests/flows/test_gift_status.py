"""After the draw: gifts marked as sent and received, the owner reveals the Santas once."""
from datetime import datetime, timezone

from sqlalchemy import select

from app.core.database.models import DELIVERY_IN_PERSON, GameResult, Room
from tests.factories import get_room, make_room, make_user

OWNER, U2, U3 = 1001, 2002, 3003
ROOM = 791044
# santa -> recipient
DRAW = ((OWNER, U2), (U2, U3), (U3, OWNER))


async def _room(session, drawn=True, **fields):
    await make_user(session, OWNER, language="eng", first_name="Olga")
    await make_user(session, U2, language="eng", first_name="Boris")
    await make_user(session, U3, language="ru", first_name="Vera")
    room = await make_room(session, owner_id=OWNER, number=ROOM, name="Family", members=(U2, U3), **fields)
    if drawn:
        for santa, recipient in DRAW:
            session.add(GameResult(room_id=room.id, sender_id=santa, recipient_id=recipient))
        room.is_closed = True
        await session.commit()
    return room


async def _result(session, santa: int) -> GameResult:
    session.expire_all()
    rows = await session.execute(select(GameResult).join(Room)
                                 .where(Room.number == ROOM, GameResult.sender_id == santa))
    return rows.scalar_one()


async def test_players_can_mark_their_gifts(tg, session):
    await _room(session)

    await tg.click(U2, f"room_menu_{ROOM}")

    buttons = tg.buttons(U2)
    assert buttons["🎁 I've sent the gift"] == f"room_gift-sent_{ROOM}"
    assert buttons["📦 I've received the gift"] == f"room_gift-received_{ROOM}"
    assert f"room_reveal_{ROOM}" not in buttons.values()


async def test_santa_marks_the_gift_sent_and_the_recipient_is_told(tg, session):
    await _room(session)

    await tg.click(U2, f"room_menu_{ROOM}")
    await tg.click(U2, f"room_gift-sent_{ROOM}")

    assert (await _result(session, U2)).sent_at is not None
    assert "Твой Тайный Санта отправил подарок" in tg.last_text(U3)
    assert "Marked: gift sent" in tg.last_text(U2)
    assert f"room_gift-sent_{ROOM}" not in tg.callback_data(U2)

    await tg.click(U2, f"room_gift-sent_{ROOM}")
    assert len(tg.messages(U3)) == 1, "the recipient is told once"


async def test_a_gift_handed_over_in_person_is_not_announced(tg, session):
    await _room(session, delivery_mode=DELIVERY_IN_PERSON)

    await tg.click(U2, f"room_menu_{ROOM}")
    assert "🎁 I've handed over the gift" in tg.buttons(U2)
    await tg.click(U2, f"room_gift-sent_{ROOM}")

    assert (await _result(session, U2)).sent_at is not None
    assert tg.messages(U3) == []
    assert "Marked: gift handed over" in tg.last_text(U2)


async def test_recipient_marks_the_gift_received_and_the_santa_is_told(tg, session):
    await _room(session)

    await tg.click(U3, f"room_menu_{ROOM}")
    await tg.click(U3, f"room_gift-received_{ROOM}")

    assert (await _result(session, U2)).received_at is not None
    assert "Your gift has arrived" in tg.last_text(U2)
    assert "Отмечено: подарок получен" in tg.last_text(U3)


async def test_owner_sees_the_progress(tg, session):
    await _room(session)
    await tg.click(U2, f"room_gift-sent_{ROOM}")
    await tg.click(U3, f"room_gift-sent_{ROOM}")
    await tg.click(U3, f"room_gift-received_{ROOM}")

    await tg.click(OWNER, f"room_menu_{ROOM}")

    assert "2 of 3 sent · 1 of 3 received" in tg.last_text(OWNER)
    await tg.click(U2, f"room_menu_{ROOM}")
    assert "of 3 sent" not in tg.last_text(U2), "only the owner sees the progress"


async def test_marks_before_the_draw_do_nothing(tg, session):
    await _room(session, drawn=False)

    await tg.click(U2, f"room_gift-sent_{ROOM}")
    await tg.click(OWNER, f"room_reveal-yes_{ROOM}")

    assert tg.messages(U3) == []
    assert (await get_room(session, ROOM)).revealed_at is None


async def test_owner_reveals_the_santas(tg, session):
    await _room(session)

    await tg.click(OWNER, f"room_menu_{ROOM}")
    await tg.click(OWNER, f"room_reveal_{ROOM}")
    assert "can't be undone" in tg.last_text(OWNER)
    assert (await get_room(session, ROOM)).revealed_at is None, "nothing happens before the confirmation"
    await tg.click(OWNER, f"room_reveal-yes_{ROOM}")

    assert (await get_room(session, ROOM)).revealed_at is not None
    assert "<tg-spoiler><b>Olga</b></tg-spoiler>" in tg.last_text(U2)
    assert "<tg-spoiler><b>Boris</b></tg-spoiler>" in tg.last_text(U3)
    assert any("<tg-spoiler><b>Vera</b></tg-spoiler>" in m.text for m in tg.messages(OWNER))

    await tg.click(U2, f"room_menu_{ROOM}")
    assert "Your Secret Santa is <b>Olga</b>" in tg.last_text(U2)
    await tg.click(OWNER, f"room_menu_{ROOM}")
    assert "revealed" in tg.last_text(OWNER)
    assert f"room_reveal_{ROOM}" not in tg.callback_data(OWNER)


async def test_the_santas_are_revealed_once(tg, session):
    await _room(session)
    await tg.click(OWNER, f"room_reveal-yes_{ROOM}")

    await tg.click(OWNER, f"room_reveal-yes_{ROOM}")

    assert len(tg.messages(U2)) == 1 and len(tg.messages(U3)) == 1


async def test_a_member_cannot_reveal(tg, session):
    await _room(session)

    await tg.click(U2, f"room_reveal-yes_{ROOM}")

    assert (await get_room(session, ROOM)).revealed_at is None
    assert tg.messages(U3) == []


async def test_santas_stay_hidden_before_the_reveal(tg, session):
    await _room(session)

    await tg.click(U2, f"room_menu_{ROOM}")

    assert "Olga" not in tg.last_text(U2)


async def test_no_thanks_before_the_gift_is_received(tg, session):
    await _room(session)
    await tg.click(U3, f"room_menu_{ROOM}")
    assert f"room_thank-santa_{ROOM}" not in tg.callback_data(U3)


async def test_recipient_thanks_the_santa_once(tg, session):
    await _room(session)
    await tg.click(U3, f"room_menu_{ROOM}")
    await tg.click(U3, f"room_gift-received_{ROOM}")
    assert tg.buttons(U3)["💌 Спасибо, Санта!"] == f"room_thank-santa_{ROOM}"

    await tg.click(U3, f"room_thank-santa_{ROOM}")

    assert (await _result(session, U2)).thanked_at is not None
    thanks = tg.last_text(U2)
    assert "Thank you, Santa!" in thanks and "Vera" in thanks and "Family" in thanks
    assert "Спасибо Санте отправлено" in tg.last_text(U3)
    assert f"room_thank-santa_{ROOM}" not in tg.callback_data(U3)

    sent_to_santa = len(tg.messages(U2))
    await tg.click(U3, f"room_thank-santa_{ROOM}")
    assert len(tg.messages(U2)) == sent_to_santa


async def test_thanks_after_the_reveal_without_a_receipt(tg, session):
    await _room(session, revealed_at=datetime.now(timezone.utc))
    await tg.click(U3, f"room_menu_{ROOM}")
    assert f"room_thank-santa_{ROOM}" in tg.callback_data(U3)


async def test_a_forged_thanks_before_the_receipt_does_nothing(tg, session):
    await _room(session)
    await tg.click(U3, f"room_thank-santa_{ROOM}")
    assert (await _result(session, U2)).thanked_at is None
    assert tg.messages(U2) == []
