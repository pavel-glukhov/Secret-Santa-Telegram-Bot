import random
from collections.abc import Sequence
from datetime import datetime, timezone

from sqlalchemy import delete, func, insert, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import exists

from app.core.config.app_config import load_config
from app.core.database.models import (DELIVERY_MAIL, Room, User, WishRoom,
                                      rooms_users)
from app.core.database.repo.wishes import WishRepo


RANDOM_NUMBER_ATTEMPTS = 5


def with_utc(moment: datetime) -> datetime:
    """A stored time with its timezone: always kept in UTC, SQLite does not return it."""
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


class RoomRepo:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, name: str, owner_id: int, budget: str,
                     user_wish: str | None, delivery_mode: str = DELIVERY_MAIL,
                     owner_plays: bool = True, previous_id: int | None = None) -> Room:
        """
        Create a new room for The Secret Santa Game
        :param name: Name of the new room
        :param owner_id: ID of the owner of the new room
        :param budget: Planned budget for the game
        :param user_wish: The wishes of the creator of the room (None: an owner who does not play)
        :param delivery_mode: DELIVERY_MAIL or DELIVERY_IN_PERSON
        :param owner_plays: False: the owner organizes and takes no part in the draw
        :param previous_id: rooms.id of the game that is played again
        :return: Room instance
        """
        result = await self.session.execute(
            select(User).filter_by(user_id=owner_id)
        )
        user = result.scalar_one_or_none()
        if not user:
            raise ValueError(f"User with id {owner_id} does not exist.")

        unique_number = await self._free_room_number()

        room = Room(name=name, budget=budget, owner_id=owner_id, number=unique_number,
                    delivery_mode=delivery_mode, owner_plays=owner_plays, previous_id=previous_id)
        self.session.add(room)
        await self.session.flush()

        await self.session.execute(
            insert(rooms_users).values(room_id=room.id, user_id=owner_id)
        )

        if user_wish is not None:
            self.session.add(WishRoom(wish=user_wish, user_id=owner_id, room_id=room.id))
        await self.session.commit()

        return room

    async def update(self, room_number: int, **kwargs) -> None:
        """
        Update data of a selected room
        :param room_number: Number of game room
        :param kwargs: Fields to update
        :return: None
        """
        result = await self.session.execute(
            select(Room).filter_by(number=room_number)
        )
        room = result.scalar_one_or_none()
        if room:
            for key, value in kwargs.items():
                setattr(room, key, value)
            await self.session.commit()

    async def planned_draws(self, numbers: list[int] | None = None) -> dict[int, datetime]:
        """Room number -> draw_at of the draws that are ahead or not finished (among numbers, if given)."""
        query = select(Room.number, Room.draw_at).where(Room.draw_at.is_not(None))
        if numbers is not None:
            query = query.where(Room.number.in_(numbers))
        rows = (await self.session.execute(query)).all()
        return {number: with_utc(draw_at) for number, draw_at in rows}

    async def fill_draw_at(self, room_number: int, draw_at: datetime) -> None:
        """Set draw_at of an open room that has none."""
        await self.session.execute(
            update(Room)
            .where(Room.number == room_number, Room.draw_at.is_(None), Room.is_closed.isnot(True))
            .values(draw_at=draw_at.astimezone(timezone.utc))
        )
        await self.session.commit()

    async def add_member(self, user_id: int, room_number: int, user_wish: str) -> bool:
        """
        Add new member to the room
        :param user_id: The telegram user_id of a user
        :param room_number: Number of game room
        :param user_wish: The wishes of the member of the room
        :return: Bool
        """
        result = await self.session.execute(
            select(Room).filter_by(number=int(room_number))
        )
        room = result.scalar_one_or_none()
        if not room:
            return False

        result = await self.session.execute(
            select(User).filter_by(user_id=int(user_id))
        )
        user = result.scalar_one_or_none()
        if not user:
            return False

        result = await self.session.execute(
            select(rooms_users).filter_by(room_id=room.id, user_id=int(user_id))
        )
        if result.scalar_one_or_none():
            return True

        await self.session.execute(
            insert(rooms_users).values(room_id=room.id, user_id=int(user_id))
        )
        await WishRepo(self.session).create_or_update_wish_for_room(
            user_id=user_id,
            room_id=room.number,  # WishRepo takes the room number
            wish=user_wish
        )

        await self.session.commit()
        return True

    async def count_players(self, room_number: int) -> int:
        """How many members of the room take part in the draw: an owner who only organizes is not counted."""
        result = await self.session.execute(
            select(func.count()).select_from(rooms_users)
            .join(Room, Room.id == rooms_users.c.room_id)
            .where(Room.number == room_number,
                   or_(Room.owner_plays.isnot(False), Room.owner_id.is_(None), rooms_users.c.user_id != Room.owner_id))
        )
        return result.scalar_one()

    async def get_list_members(self, room_number: int) -> list[User] | None:
        """
        Get all members of room
        :param room_number: Number of game room
        :return: List of User instances or None
        """
        result = await self.session.execute(
            select(Room).filter_by(number=room_number)
        )
        room = result.scalar_one_or_none()
        if not room:
            return None

        result = await self.session.execute(
            select(User)
            .join(rooms_users, rooms_users.c.user_id == User.user_id)
            .filter(rooms_users.c.room_id == room.id)
        )
        return result.scalars().all()

    async def remove_member(self, user_id: int, room_number: int) -> None:
        """
        Remove member from a room
        :param user_id: The telegram user_id of a user
        :param room_number: Number of game room
        :return: None
        """
        result = await self.session.execute(
            select(Room).filter_by(number=room_number)
        )
        room = result.scalar_one_or_none()
        if not room:
            return

        await self.session.execute(
            delete(rooms_users).where(
                rooms_users.c.room_id == room.id,
                rooms_users.c.user_id == user_id
            )
        )
        await self.session.execute(
            delete(WishRoom).where(
                WishRoom.room_id == room.id,
                WishRoom.user_id == user_id
            )
        )
        await self.session.commit()

    async def is_exists(self, room_number: int) -> bool:
        """
        Check if room exists
        :param room_number: Number of game room
        :return: Bool
        """
        result = await self.session.execute(select(exists().where(Room.number == room_number)))
        return result.scalar()

    async def is_member(self, user_id: int, room_number: int) -> bool:
        """
        Checking if user is member of room
        :param user_id: The telegram user_id of a user
        :param room_number: Number of game room
        :return: Bool
        """
        result = await self.session.execute(
            select(exists().where(
                rooms_users.c.room_id == Room.id,
                rooms_users.c.user_id == user_id,
                Room.number == room_number,
            ))
        )
        return result.scalar()

    async def get(self, room_number: int) -> Room | None:
        """
        Get Room instance
        :param room_number: Number of game room.
        :return: Room instance or None if not found.
        """
        result = await self.session.execute(
            select(Room).filter_by(number=room_number)
        )
        return result.scalar_one_or_none()

    async def change_owner(self, username: str, room_number: int) -> User | bool:
        """
        Change owner of the room.
        :param username: Telegram username of the new owner.
        :param room_number: Room number of the room.
        :return: User instance if owner changed successfully, else False.

        The new owner is a member who plays. An owner who only organized the
        room took no part in it and leaves it (wish and membership).
        """
        result = await self.session.execute(
            select(Room, User)
            .join(rooms_users, rooms_users.c.room_id == Room.id)
            .join(User, User.user_id == rooms_users.c.user_id)
            # Telegram usernames are case-insensitive
            .filter(Room.number == room_number, func.lower(User.username) == username.lower())
        )
        row = result.first()
        if not row:
            return False

        room, user = row
        previous_owner_id, organized = room.owner_id, room.owner_plays is False
        room.owner_id = user.user_id
        room.owner_plays = True
        await self.session.commit()
        if organized and previous_owner_id is not None:
            await self.remove_member(previous_owner_id, room_number)
        return user

    async def get_all_users_of_room(self, user_id: int) -> Sequence[Room]:
        """
        Get all rooms where the user is a member (the name is historical)
        :param user_id: Telegram user ID of the user
        :return: List of Room instances
        """
        result = await self.session.execute(
            select(Room)
            .join(rooms_users)
            .filter(rooms_users.c.user_id == user_id)
        )
        return result.scalars().all()

    async def delete(self, room_number: int) -> bool:
        """
        Delete room by room number.
        :param room_number: Room number to delete.
        :return: True if deleted, False otherwise.
        """
        result = await self.session.execute(
            select(Room).filter_by(number=room_number)
        )
        room = result.scalar_one_or_none()
        if not room:
            return False

        await self.session.delete(room)
        await self.session.commit()
        return True

    async def is_owner(self, user_id: int, room_number: int) -> bool:
        """
        Check if user is the owner of the room
        :param user_id: Telegram user ID of the user
        :param room_number: Room number to check
        :return: True if user is the owner, False otherwise
        """
        result = await self.session.execute(
            select(exists().where(
                Room.number == room_number,
                Room.owner_id == user_id
            ))
        )
        return result.scalar()

    async def get_all_rooms(self) -> Sequence[Room]:
        """
        Get all rooms
        :return: List of Room instances
        """
        result = await self.session.execute(select(Room))
        return result.scalars().all()

    async def count_rooms(self) -> int:
        """
        Count the total number of rooms
        :return: Total number of rooms
        """
        result = await self.session.execute(
            select(func.count()).select_from(Room)
        )
        return result.scalar()

    async def get_count_user_rooms(self, user_id: int) -> int:
        """
        The open rooms a user owns: the room limit counts them, a finished
        game (a closed room) does not take a place.
        """
        result = await self.session.execute(
            select(func.count()).select_from(Room).filter_by(owner_id=user_id, is_closed=False)
        )
        return result.scalar()

    async def _free_room_number(self) -> int:
        """
        A random room number nobody uses. A few random numbers are tried
        first (one query each); only when they are all taken, which happens
        when the pool is nearly full, all used numbers are loaded.
        """
        min_number, max_number = self._number_range()
        for _ in range(RANDOM_NUMBER_ATTEMPTS):
            number = random.randint(min_number, max_number)
            if not await self.is_exists(number):
                return number
        used = (await self.session.execute(select(Room.number))).scalars().all()
        return await self._get_room_unique_number(used)

    @staticmethod
    def _number_range() -> tuple[int, int]:
        length = load_config().room.room_number_length
        return 10 ** (length - 1), 10 ** length - 1

    @staticmethod
    async def _get_room_unique_number(list_of_rooms) -> int:
        min_number, max_number = RoomRepo._number_range()
        used_numbers = set(list_of_rooms)

        if len(used_numbers) >= max_number - min_number + 1:
            raise ValueError("There are no unique room numbers available. The pool of numbers has ended."
                             "Solution: it is necessary to expand the range.")

        while True:
            number = random.randint(min_number, max_number)
            if number not in used_numbers:
                return number
