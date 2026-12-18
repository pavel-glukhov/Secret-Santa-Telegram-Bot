"""Anonymous chat santa <-> recipient after the draw (MessageToRecipient / MessageToSanta FSM)."""
from sqlalchemy import insert

from app.bot.states.communication_states import (MessageToRecipient,
                                                 MessageToSanta)
from app.core.database.models import GameResult
from tests.factories import make_room, make_user, user_messages

A, B, C = 1001, 2002, 3003  # santa chain: A -> B -> C -> A
ROOM = 890123


async def _closed_room_after_draw(session, language="eng"):
    for uid in (A, B, C):
        await make_user(session, uid, language=language, username=f"secret{uid}", first_name=f"Real{uid}")
    room = await make_room(session, owner_id=A, number=ROOM, name="Family", members=(B, C),
                           wishes={A: "a", B: "b", C: "c"}, is_closed=True)
    for sender, recipient in ((A, B), (B, C), (C, A)):
        await session.execute(insert(GameResult).values(room_id=room.id, sender_id=sender, recipient_id=recipient))
    await session.commit()


async def test_closed_room_menu_shows_recipient_and_chat_buttons(tg, session):
    await _closed_room_after_draw(session)
    await tg.click(A, f"room_menu_{ROOM}")
    assert f"Real{B}" in tg.last_text(A)
    data = tg.callback_data(A)
    assert f"room_closed-con-san_{ROOM}" in data and f"room_closed-con-rec_{ROOM}" in data


async def test_santa_writes_to_recipient(tg, session):
    await _closed_room_after_draw(session)
    await tg.click(A, f"room_closed-con-rec_{ROOM}")
    assert await tg.state(A) == MessageToRecipient.waiting_message.state

    await tg.send(A, "What size are you?")
    assert await tg.state(A) is None

    received = "\n".join(m.text for m in tg.messages(B))
    assert "What size are you?" in received
    assert f"secret{A}" not in received and f"Real{A}" not in received, "santa must stay anonymous"
    assert f"room_closed-con-san_{ROOM}" in tg.callback_data(B), "recipient can reply to santa"
    assert tg.messages(C) == []

    stored = await user_messages(session)
    assert [(m.sender_id, m.recipient_id, m.message) for m in stored] == [(A, B, "What size are you?")]


async def test_recipient_writes_to_santa(tg, session):
    await _closed_room_after_draw(session)
    await tg.click(B, f"room_closed-con-san_{ROOM}")
    assert await tg.state(B) == MessageToSanta.waiting_message.state
    await tg.send(B, "Thank you!")
    assert "Thank you!" in "\n".join(m.text for m in tg.messages(A))
    assert f"room_closed-con-rec_{ROOM}" in tg.callback_data(A)
    stored = await user_messages(session)
    assert [(m.sender_id, m.recipient_id) for m in stored] == [(B, A)]


async def test_reply_chain(tg, session):
    await _closed_room_after_draw(session)
    await tg.click(A, f"room_closed-con-rec_{ROOM}")
    await tg.send(A, "Hi")
    await tg.click(B, tg.buttons(B)[next(iter(tg.buttons(B)))])  # 'reply' button
    await tg.send(B, "Hello santa")
    assert "Hello santa" in "\n".join(m.text for m in tg.messages(A))


async def test_chat_between_users_without_language(tg, session):
    await _closed_room_after_draw(session, language=None)
    await tg.click(A, f"room_closed-con-rec_{ROOM}")
    await tg.send(A, "Hi")
    assert "Hi" in "\n".join(m.text for m in tg.messages(B))


async def test_message_with_html_chars_is_delivered(tg, session):
    await _closed_room_after_draw(session)
    await tg.click(A, f"room_closed-con-rec_{ROOM}")
    await tg.send(A, "size < 42 & > 40")
    assert tg.api.errors == []
    assert "size < 42 & > 40" in "\n".join(m.text for m in tg.messages(B))


async def test_sticker_instead_of_message_does_not_crash(tg, session):
    await _closed_room_after_draw(session)
    await tg.click(A, f"room_closed-con-rec_{ROOM}")
    await tg.send_sticker(A)
    assert await tg.state(A) == MessageToRecipient.waiting_message.state


async def test_user_outside_draw_cannot_message(tg, session):
    await _closed_room_after_draw(session)
    await make_user(session, 4004, language="eng")
    await tg.click(4004, f"room_closed-con-rec_{ROOM}")
    await tg.send(4004, "spam")
    assert all("spam" not in m.text for uid in (A, B, C) for m in tg.messages(uid))
