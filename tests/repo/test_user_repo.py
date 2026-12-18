from app.core.database.repo.users import UserRepo
from tests.factories import get_user, make_room, make_user


async def test_get_or_create_creates_once(session):
    repo = UserRepo(session)
    user, created = await repo.get_or_create(1, username="a", first_name="A")
    assert created and user.username == "a"
    again, created = await repo.get_or_create(1, username="other")
    assert not created and again.username == "a"


async def test_get_user_or_none_by_id_and_username(session):
    await make_user(session, 1, username="alice")
    repo = UserRepo(session)
    assert (await repo.get_user_or_none(1)).username == "alice"
    assert (await repo.get_user_or_none("alice")).user_id == 1
    assert await repo.get_user_or_none(2) is None
    assert await repo.get_user_or_none("bob") is None


async def test_update_user(session):
    await make_user(session, 1)
    await UserRepo(session).update_user(1, timezone="UTC", language="eng")
    user = await get_user(session, 1)
    assert (user.timezone, user.language) == ("UTC", "eng")


async def test_disable_and_enable(session):
    await make_user(session, 1)
    repo = UserRepo(session)
    await repo.disable_user(1)
    assert (await get_user(session, 1)).is_active is False
    await repo.enable_user(1)
    assert (await get_user(session, 1)).is_active is True


async def test_rooms_where_owner_and_is_room_owner(session):
    owner = await make_user(session, 1)
    await make_user(session, 2)
    await make_room(session, owner_id=1, number=111111)
    await make_room(session, owner_id=2, number=222222, members=(1,))
    repo = UserRepo(session)
    assert [r.number for r in await repo.list_rooms_where_owner(owner)] == [111111]
    assert await repo.is_room_owner(owner, 111111) is True
    assert await repo.is_room_owner(owner, 222222) is False
    assert await repo.is_room_owner(owner, 999999) is False


async def test_get_user_language(session):
    await make_user(session, 1, language="kaz")
    await make_user(session, 2)
    repo = UserRepo(session)
    assert await repo.get_user_language(1) == "kaz"
    assert await repo.get_user_language(2) is None
    assert await repo.get_user_language(3) is None


async def test_delete_user_without_history(session):
    await make_user(session, 1)
    await UserRepo(session).delete_user(1)
    assert await get_user(session, 1) is None


async def test_delete_user_who_owns_room_and_is_member(session):
    await make_user(session, 1)
    await make_user(session, 2)
    await make_room(session, owner_id=1, number=111111, members=(2,), wishes={1: "x"})
    await UserRepo(session).delete_user(1)
    from tests.factories import get_room, member_ids
    room = await get_room(session, 111111)
    assert room is not None and room.owner_id is None
    assert await member_ids(session, 111111) == {2}


async def test_delete_user_who_took_part_in_a_draw(session):
    """game_results FKs to users have no ON DELETE rule, unlike every other FK to users."""
    from sqlalchemy import insert

    from app.core.database.models import GameResult
    for uid in (1, 2):
        await make_user(session, uid)
    room = await make_room(session, owner_id=1, number=111111, members=(2,))
    await session.execute(insert(GameResult).values(room_id=room.id, sender_id=1, recipient_id=2))
    await session.commit()
    await UserRepo(session).delete_user(2)
    assert await get_user(session, 2) is None
