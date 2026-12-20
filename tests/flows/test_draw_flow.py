"""The draw job: run twice, temporary errors, results without optional data."""
from aiogram.exceptions import TelegramRetryAfter
from aiogram.methods import SendChatAction

from app.bot.communication.result_mailing import send_result_of_game
from app.bot.loader import bot
from tests.factories import game_results, make_room, make_user

A, B, C = 1001, 2002, 3003
ROOM = 790123


async def _room(session, **user_fields):
    for uid in (A, B, C):
        await make_user(session, uid, language="eng", **user_fields)
    await make_room(session, owner_id=A, number=ROOM, name="Family", members=(B, C))


async def test_job_run_twice_makes_one_draw(tg, session):
    await _room(session)
    await send_result_of_game(room_number=ROOM)
    await send_result_of_game(room_number=ROOM)
    assert len(await game_results(session, ROOM)) == 3
    assert all(len(tg.messages(uid)) == 1 for uid in (A, B, C))


async def test_flood_limit_does_not_drop_a_member(tg, session, monkeypatch):
    await _room(session)
    original = bot.send_chat_action
    flooded = set()

    async def send_chat_action(chat_id, *args, **kwargs):
        if chat_id == C and C not in flooded:
            flooded.add(C)
            raise TelegramRetryAfter(method=SendChatAction(chat_id=C, action="typing"),
                                     message="Too Many Requests", retry_after=0)
        return await original(chat_id, *args, **kwargs)

    monkeypatch.setattr(bot, "send_chat_action", send_chat_action)
    await send_result_of_game(room_number=ROOM)
    assert {r.sender_id for r in await game_results(session, ROOM)} == {A, B, C}


async def test_result_for_recipient_without_name_and_wish(tg, session):
    await _room(session, first_name=None, last_name=None, username=None)
    await send_result_of_game(room_number=ROOM)
    text = tg.messages(A)[0].text
    assert "None" not in text
    assert "name not provided" in text and "no wishes yet" in text
