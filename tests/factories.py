"""Direct DB helpers for arranging test data (no application code involved)."""
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.models import (GameResult, Room, User, UsersMessages,
                                      WishRoom, rooms_users)


async def make_user(session: AsyncSession, user_id: int, **fields) -> User:
    fields.setdefault("first_name", f"Name{user_id}")
    fields.setdefault("username", f"user{user_id}")
    user = User(user_id=user_id, **fields)
    session.add(user)
    await session.commit()
    return user


async def make_room(session: AsyncSession, owner_id: int, number: int = 123456,
                    name: str = "Office", budget: str = "1000",
                    members: tuple[int, ...] = (), wishes: dict[int, str] | None = None,
                    **fields) -> Room:
    room = Room(name=name, number=number, budget=budget, owner_id=owner_id, **fields)
    session.add(room)
    await session.flush()
    for user_id in dict.fromkeys(u for u in (owner_id, *members) if u is not None):
        await session.execute(insert(rooms_users).values(room_id=room.id, user_id=user_id))
    for user_id, wish in (wishes or {}).items():
        session.add(WishRoom(room_id=room.id, user_id=user_id, wish=wish))
    await session.commit()
    return room


async def member_ids(session: AsyncSession, room_number: int) -> set[int]:
    rows = await session.execute(
        select(rooms_users.c.user_id).join(Room, Room.id == rooms_users.c.room_id)
        .where(Room.number == room_number))
    return set(rows.scalars().all())


async def wish_of(session: AsyncSession, user_id: int, room_number: int) -> str | None:
    rows = await session.execute(
        select(WishRoom.wish).join(Room, Room.id == WishRoom.room_id)
        .where(Room.number == room_number, WishRoom.user_id == user_id))
    return rows.scalar_one_or_none()


async def get_room(session: AsyncSession, number: int) -> Room | None:
    session.expire_all()
    return (await session.execute(select(Room).where(Room.number == number))).scalar_one_or_none()


async def get_user(session: AsyncSession, user_id: int) -> User | None:
    session.expire_all()
    return await session.get(User, user_id)


async def game_results(session: AsyncSession, room_number: int) -> list:
    """Rows with .sender_id / .recipient_id (plain rows, safe after expire_all)."""
    rows = await session.execute(
        select(GameResult.sender_id, GameResult.recipient_id)
        .join(Room, Room.id == GameResult.room_id).where(Room.number == room_number))
    return list(rows.all())


async def user_messages(session: AsyncSession) -> list[UsersMessages]:
    return list((await session.execute(select(UsersMessages))).scalars().all())
