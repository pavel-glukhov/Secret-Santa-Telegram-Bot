"""What a Santa reads in the draw result: the room, its budget and the hidden recipient."""
from app.bot.communication.result_mailing import send_result_of_game
from tests.factories import game_results, make_room, make_user

A, B, C = 1001, 2002, 3003
ROOM = 790789


async def test_result_names_the_room_and_budget_and_hides_the_recipient(tg, session):
    for uid, name in ((A, "Anna"), (B, "Boris"), (C, "Chloe")):
        await make_user(session, uid, language="eng", first_name=name, last_name=None)
    await make_room(session, owner_id=A, number=ROOM, name="Family", budget="$50", members=(B, C))

    await send_result_of_game(room_number=ROOM)

    recipient_of = {r.sender_id: r.recipient_id for r in await game_results(session, ROOM)}
    names = {A: "Anna", B: "Boris", C: "Chloe"}
    for santa in (A, B, C):
        text = tg.messages(santa)[0].text
        assert "Family" in text and "$50" in text
        assert f"<tg-spoiler><b>{names[recipient_of[santa]]}</b></tg-spoiler>" in text
