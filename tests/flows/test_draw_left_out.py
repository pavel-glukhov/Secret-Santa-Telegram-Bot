"""The owner is told who took no part in the draw because the bot could not reach them."""
from app.bot.communication.result_mailing import send_result_of_game
from tests.factories import game_results, make_room, make_user

OWNER, U2, U3, U4, U5 = 1001, 2002, 3003, 4004, 5005
ROOM = 790777


async def _room(session, owner_language="eng"):
    await make_user(session, OWNER, language=owner_language, first_name="Olga", last_name=None)
    for uid, name in ((U2, "Alice"), (U3, "Boris"), (U4, "<Dan & Co>"), (U5, "Eve")):
        await make_user(session, uid, language="eng", first_name=name, last_name=None)
    await make_room(session, owner_id=OWNER, number=ROOM, name="Family", members=(U2, U3, U4, U5))


async def test_the_owner_learns_who_was_left_out(tg, session):
    await _room(session)
    tg.api.blocked.update({U4, U5})

    await send_result_of_game(room_number=ROOM)

    assert {r.sender_id for r in await game_results(session, ROOM)} == {OWNER, U2, U3}
    result, notice = tg.messages(OWNER)
    assert "took place without" in notice.text
    assert "&lt;Dan &amp; Co&gt;, Eve" in notice.text
    assert "Alice" not in notice.text and "Boris" not in notice.text


async def test_the_notice_is_in_the_owner_language(tg, session):
    await _room(session, owner_language="ru")
    tg.api.blocked.add(U5)
    await send_result_of_game(room_number=ROOM)
    assert "прошла без: Eve" in tg.last_text(OWNER)


async def test_no_notice_when_everyone_took_part(tg, session):
    await _room(session)
    await send_result_of_game(room_number=ROOM)
    assert len(tg.messages(OWNER)) == 1


async def test_the_players_get_only_their_results(tg, session):
    await _room(session)
    tg.api.blocked.add(U5)
    await send_result_of_game(room_number=ROOM)
    assert len(tg.messages(U2)) == 1 and len(tg.messages(U3)) == 1


async def test_an_owner_who_blocked_the_bot_gets_nothing(tg, session):
    await _room(session)
    tg.api.blocked.update({OWNER, U5})
    await send_result_of_game(room_number=ROOM)
    assert len(await game_results(session, ROOM)) == 3
    assert tg.messages(OWNER) == []
