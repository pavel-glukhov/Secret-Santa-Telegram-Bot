import pytest

from app.core.database.repo.rooms import RoomRepo
from tests.factories import (get_room, make_room, make_user, member_ids,
                             wish_of)


async def test_create_room_adds_owner_as_member_with_wish(session):
    await make_user(session, 1)
    room = await RoomRepo(session).create(name="Office", owner_id=1, budget="100", user_wish="Tea")
    assert 100000 <= room.number <= 999999
    assert await member_ids(session, room.number) == {1}
    assert await wish_of(session, 1, room.number) == "Tea"


async def test_create_room_for_unknown_user(session):
    with pytest.raises(ValueError):
        await RoomRepo(session).create(name="Office", owner_id=1, budget="100", user_wish="Tea")


async def test_room_numbers_are_unique(session, monkeypatch):
    await make_user(session, 1)
    await make_room(session, owner_id=1, number=100000)
    import random
    values = iter([100000, 100000, 100001])
    monkeypatch.setattr(random, "randint", lambda a, b: next(values))
    room = await RoomRepo(session).create(name="B", owner_id=1, budget="1", user_wish="w")
    assert room.number == 100001


async def test_unique_number_pool_exhausted():
    with pytest.raises(ValueError):
        await RoomRepo._get_room_unique_number(list(range(100000, 1000000)))


async def test_update(session):
    await make_user(session, 1)
    await make_room(session, owner_id=1, number=111111)
    await RoomRepo(session).update(111111, name="New", budget="5")
    room = await get_room(session, 111111)
    assert (room.name, room.budget) == ("New", "5")
    await RoomRepo(session).update(999999, name="Nothing")  # no error for missing room


async def test_add_member_stores_wish(session):
    await make_user(session, 1)
    await make_user(session, 2)
    await make_room(session, owner_id=1, number=111111)
    assert await RoomRepo(session).add_member(2, 111111, "Book") is True
    assert await member_ids(session, 111111) == {1, 2}
    assert await wish_of(session, 2, 111111) == "Book"


async def test_add_member_is_idempotent(session):
    await make_user(session, 1)
    await make_room(session, owner_id=1, number=111111)
    assert await RoomRepo(session).add_member(1, 111111, "x") is True
    assert await member_ids(session, 111111) == {1}


async def test_add_member_unknown_room_or_user(session):
    await make_user(session, 1)
    await make_room(session, owner_id=1, number=111111)
    repo = RoomRepo(session)
    assert await repo.add_member(1, 999999, "x") is False
    assert await repo.add_member(5, 111111, "x") is False


async def test_get_list_members(session):
    for uid in (1, 2, 3):
        await make_user(session, uid)
    await make_room(session, owner_id=1, number=111111, members=(2,))
    repo = RoomRepo(session)
    assert {u.user_id for u in await repo.get_list_members(111111)} == {1, 2}
    assert await repo.get_list_members(999999) is None


async def test_remove_member_removes_wish(session):
    await make_user(session, 1)
    await make_user(session, 2)
    await make_room(session, owner_id=1, number=111111, members=(2,), wishes={2: "x"})
    await RoomRepo(session).remove_member(2, 111111)
    assert await member_ids(session, 111111) == {1}
    assert await wish_of(session, 2, 111111) is None


async def test_is_exists_is_member_get(session):
    await make_user(session, 1)
    await make_user(session, 2)
    await make_room(session, owner_id=1, number=111111)
    repo = RoomRepo(session)
    assert await repo.is_exists(111111) and not await repo.is_exists(999999)
    assert await repo.is_member(1, 111111) and not await repo.is_member(2, 111111)
    assert not await repo.is_member(1, 999999)
    assert (await repo.get(111111)).number == 111111
    assert await repo.get(999999) is None


async def test_change_owner_only_to_member(session):
    await make_user(session, 1, username="owner")
    await make_user(session, 2, username="member")
    await make_user(session, 3, username="stranger")
    await make_room(session, owner_id=1, number=111111, members=(2,))
    repo = RoomRepo(session)
    assert await repo.change_owner("stranger", 111111) is False
    assert (await get_room(session, 111111)).owner_id == 1
    new_owner = await repo.change_owner("member", 111111)
    assert new_owner.user_id == 2
    assert (await get_room(session, 111111)).owner_id == 2


async def test_get_all_users_of_room(session):
    await make_user(session, 1)
    await make_user(session, 2)
    await make_room(session, owner_id=1, number=111111)
    await make_room(session, owner_id=2, number=222222, members=(1,))
    await make_room(session, owner_id=2, number=333333)
    rooms = await RoomRepo(session).get_all_users_of_room(1)
    assert {r.number for r in rooms} == {111111, 222222}


async def test_delete_cascades(session):
    from sqlalchemy import insert, select

    from app.core.database.models import GameResult, UsersMessages, WishRoom
    for uid in (1, 2):
        await make_user(session, uid)
    room = await make_room(session, owner_id=1, number=111111, members=(2,), wishes={1: "a", 2: "b"})
    await session.execute(insert(GameResult).values(room_id=room.id, sender_id=1, recipient_id=2))
    await session.execute(insert(UsersMessages).values(room_id=room.id, sender_id=1, recipient_id=2, message="m"))
    await session.commit()

    repo = RoomRepo(session)
    assert await repo.delete(111111) is True
    assert await repo.delete(111111) is False
    assert await member_ids(session, 111111) == set()
    for model in (WishRoom, GameResult, UsersMessages):
        assert (await session.execute(select(model))).first() is None, model.__name__


async def test_is_owner(session):
    await make_user(session, 1)
    await make_user(session, 2)
    await make_room(session, owner_id=1, number=111111, members=(2,))
    repo = RoomRepo(session)
    assert await repo.is_owner(1, 111111) is True
    assert await repo.is_owner(2, 111111) is False
    assert await repo.is_owner(1, 999999) is False


async def test_counts_and_get_all(session):
    await make_user(session, 1)
    await make_user(session, 2)
    await make_room(session, owner_id=1, number=111111)
    await make_room(session, owner_id=1, number=222222)
    await make_room(session, owner_id=2, number=333333, members=(1,))
    repo = RoomRepo(session)
    assert await repo.count_rooms() == 3
    assert len(await repo.get_all_rooms()) == 3
    assert await repo.get_count_user_rooms(1) == 2
    assert await repo.get_count_user_rooms(3) == 0


async def test_closed_rooms_are_not_counted_for_the_limit(session):
    await make_user(session, 1)
    await make_room(session, owner_id=1, number=111111)
    await make_room(session, owner_id=1, number=222222, is_closed=True)
    assert await RoomRepo(session).get_count_user_rooms(1) == 1
