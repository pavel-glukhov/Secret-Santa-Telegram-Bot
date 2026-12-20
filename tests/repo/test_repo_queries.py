"""Repository methods added in the refactoring."""
from app.core.database.repo.game_result import GameResultRepo
from app.core.database.repo.users import UserRepo
from app.core.database.repo.wishes import WishRepo
from tests.factories import game_results, get_room, get_user, make_room, make_user

ROOM = 111222


async def _room(session):
    for uid in (1, 2, 3):
        await make_user(session, uid, username=f"user{uid}")
    return await make_room(session, owner_id=1, number=ROOM, members=(2, 3), wishes={1: "a", 2: "b"})


async def test_save_draw_stores_pairs_and_closes_room(session):
    room = await _room(session)
    await GameResultRepo(session).save_draw(room, [(1, 2), (2, 3), (3, 1)])
    assert {(r.sender_id, r.recipient_id) for r in await game_results(session, ROOM)} == {(1, 2), (2, 3), (3, 1)}
    stored = await get_room(session, ROOM)
    assert stored.is_closed and stored.closed_at is not None
    assert await GameResultRepo(session).get_room_id_count(ROOM) == 3


async def test_room_wishes(session):
    await _room(session)
    assert await WishRepo(session).get_room_wishes(ROOM) == {1: "a", 2: "b"}
    assert await WishRepo(session).get_room_wishes(999999) == {}


async def test_user_by_username_ignores_case(session):
    await _room(session)
    assert (await UserRepo(session).get_user_or_none("USER2")).user_id == 2


async def test_sync_username_takes_it_from_a_stale_holder(session):
    await _room(session)
    await UserRepo(session).sync_username(1, "user2")
    assert (await get_user(session, 1)).username == "user2"
    assert (await get_user(session, 2)).username is None
