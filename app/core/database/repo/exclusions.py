from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.database.models import Room, RoomExclusion, rooms_users


def ordered(first_id: int, second_id: int) -> tuple[int, int]:
    """A pair is stored once, the smaller id first."""
    return (first_id, second_id) if first_id < second_id else (second_id, first_id)


class ExclusionRepo:
    """Pairs of room members who must not draw each other."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def pairs(self, room_number: int) -> list[tuple[int, int]]:
        """
        The pairs of the room whose both members are still in it: a pair
        with a member who left is kept, and counts again if the member returns.
        """
        first, second = aliased(rooms_users), aliased(rooms_users)
        result = await self.session.execute(
            select(RoomExclusion.first_id, RoomExclusion.second_id)
            .join(Room, RoomExclusion.room_id == Room.id)
            .join(first, (first.c.room_id == Room.id) & (first.c.user_id == RoomExclusion.first_id))
            .join(second, (second.c.room_id == Room.id) & (second.c.user_id == RoomExclusion.second_id))
            .filter(Room.number == room_number)
            .order_by(RoomExclusion.id)
        )
        return [(first_id, second_id) for first_id, second_id in result.all()]

    async def add(self, room_number: int, first_id: int, second_id: int) -> bool:
        """False when the pair is already there."""
        room_id = await self._room_id(room_number)
        first_id, second_id = ordered(first_id, second_id)
        # checked first: a failed insert would roll back and expire the objects of the session
        exists = await self.session.execute(
            select(RoomExclusion.id).filter_by(room_id=room_id, first_id=first_id, second_id=second_id))
        if exists.first():
            return False
        self.session.add(RoomExclusion(room_id=room_id, first_id=first_id, second_id=second_id))
        await self.session.commit()
        return True

    async def remove(self, room_number: int, first_id: int, second_id: int) -> bool:
        room_id = await self._room_id(room_number)
        first_id, second_id = ordered(first_id, second_id)
        result = await self.session.execute(
            delete(RoomExclusion).filter_by(room_id=room_id, first_id=first_id, second_id=second_id))
        await self.session.commit()
        return result.rowcount > 0

    async def _room_id(self, room_number: int) -> int:
        return (await self.session.execute(select(Room.id).filter_by(number=room_number))).scalar_one()
