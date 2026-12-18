"""Draw edge cases around missing owners."""
import asyncio

from app.bot.communication.result_mailing import send_result_of_game
from tests.factories import game_results, get_room, make_room, make_user

U2, U3 = 2002, 3003
ROOM = 789014


async def test_not_enough_players_in_room_without_owner(tg, session):
    """rooms.owner_id is SET NULL when the owner deletes the account."""
    for uid in (U2, U3):
        await make_user(session, uid, language="eng")
    await make_room(session, owner_id=None, number=ROOM, members=(U2, U3))

    await send_result_of_game(room_number=ROOM, semaphore=asyncio.Semaphore(1))

    assert await game_results(session, ROOM) == []
    assert (await get_room(session, ROOM)).is_closed is True
