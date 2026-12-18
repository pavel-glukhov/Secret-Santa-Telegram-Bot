from app.core.database.repo.communication import CommunicationRepo
from app.core.database.repo.game_result import GameResultRepo
from app.core.database.repo.wishes import WishRepo
from tests.factories import (game_results, make_room, make_user,
                             user_messages, wish_of)

ROOM = 111111


async def _room(session, members=(2, 3)):
    for uid in (1, *members):
        await make_user(session, uid)
    return await make_room(session, owner_id=1, number=ROOM, members=members)


# --- WishRepo (all methods take the public room *number*) ------------------

async def test_wish_create_get_update(session):
    await _room(session)
    repo = WishRepo(session)
    assert await repo.get(2, ROOM) is None
    await repo.create_or_update_wish_for_room(wish="Tea", user_id=2, room_id=ROOM)
    assert await repo.get(2, ROOM) == "Tea"
    await repo.create_or_update_wish_for_room(wish="Coffee", user_id=2, room_id=ROOM)
    assert await repo.get(2, ROOM) == "Coffee"


async def test_wish_is_per_room(session):
    await _room(session)
    await make_room(session, owner_id=1, number=222222, members=(2,))
    repo = WishRepo(session)
    await repo.create_or_update_wish_for_room(wish="A", user_id=2, room_id=ROOM)
    await repo.create_or_update_wish_for_room(wish="B", user_id=2, room_id=222222)
    assert (await repo.get(2, ROOM), await repo.get(2, 222222)) == ("A", "B")


async def test_wish_for_unknown_room_or_user_is_ignored(session):
    await _room(session)
    repo = WishRepo(session)
    await repo.create_or_update_wish_for_room(wish="x", user_id=99, room_id=ROOM)
    await repo.create_or_update_wish_for_room(wish="x", user_id=2, room_id=999999)
    assert await wish_of(session, 99, ROOM) is None


async def test_wish_delete_by_room_number(session):
    await _room(session)
    repo = WishRepo(session)
    await repo.create_or_update_wish_for_room(wish="Tea", user_id=2, room_id=ROOM)
    await repo.delete(user_id=2, room_id=ROOM)
    assert await repo.get(2, ROOM) is None


# --- GameResultRepo (room_id argument is the room number) ------------------

async def test_game_result_insert_and_lookups(session):
    await _room(session)
    repo = GameResultRepo(session)
    for sender, recipient in ((1, 2), (2, 3), (3, 1)):
        await repo.insert(ROOM, recipient_id=recipient, sender_id=sender)

    assert await repo.get_room_id_count(ROOM) == 3
    assert await repo.get_room_id_count(999999) == 0
    assert (await repo.get_recipient(ROOM, 1)).user_id == 2
    assert (await repo.get_sender(ROOM, 1)).user_id == 3
    assert await repo.get_recipient(ROOM, 99) is None
    assert await repo.get_sender(999999, 1) is None
    assert {(r.sender_id, r.recipient_id) for r in await game_results(session, ROOM)} == {(1, 2), (2, 3), (3, 1)}


async def test_game_result_lookups_are_scoped_to_room(session):
    await _room(session)
    await make_room(session, owner_id=1, number=222222, members=(2, 3))
    repo = GameResultRepo(session)
    await repo.insert(ROOM, recipient_id=2, sender_id=1)
    await repo.insert(222222, recipient_id=3, sender_id=1)
    assert (await repo.get_recipient(ROOM, 1)).user_id == 2
    assert (await repo.get_recipient(222222, 1)).user_id == 3


# --- CommunicationRepo -------------------------------------------------------

async def test_communication_insert(session):
    room = await _room(session)
    await CommunicationRepo(session).insert(room=room, recipient_id=2, sender_id=1, message="hi")
    stored = await user_messages(session)
    assert [(m.room_id, m.sender_id, m.recipient_id, m.message) for m in stored] == [(room.id, 1, 2, "hi")]
    assert stored[0].sent_at is not None
