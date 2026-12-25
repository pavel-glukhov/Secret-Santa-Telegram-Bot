from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database.models import GameResult, Room, User


class GameResultRepo:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def insert(self, room_id: int,
                     recipient_id: int,
                     sender_id: int) -> GameResult:
        """Create game result record"""
        room_result = await self.session.execute(
            select(Room).filter_by(number=room_id)
        )
        room = room_result.scalars().first()

        recipient_result = await self.session.execute(
            select(User).filter_by(user_id=recipient_id)
        )
        recipient = recipient_result.scalars().first()

        sender_result = await self.session.execute(
            select(User).filter_by(user_id=sender_id)
        )
        sender = sender_result.scalars().first()

        result = GameResult(
            room_id=room.id,
            recipient_id=recipient.user_id,
            sender_id=sender.user_id
        )
        self.session.add(result)
        await self.session.commit()
        await self.session.refresh(result)
        return result

    async def get_recipient(self,
                            room_id: int,
                            user_id: int
                            ) -> User | None:
        """Get result for specific user"""
        results = await self.session.execute(
            select(GameResult)
            .filter_by(sender_id=user_id)
            .join(Room)
            .filter_by(number=room_id)
            .options(selectinload(GameResult.recipient))
        )
        result = results.scalars().first()
        if not result:
            return None
        return result.recipient

    async def get_room_pairs(self, room_number: int) -> list[GameResult]:
        """The draw results of the room with their senders and recipients loaded."""
        result = await self.session.execute(
            select(GameResult)
            .join(Room)
            .filter(Room.number == room_number)
            .options(selectinload(GameResult.sender), selectinload(GameResult.recipient))
        )
        return list(result.scalars().all())

    async def pairs_of(self, room_db_id: int | None) -> set[tuple[int, int]]:
        """(sender_id, recipient_id) of the draw of a room (rooms.id); users deleted since are left out."""
        if room_db_id is None:
            return set()
        result = await self.session.execute(
            select(GameResult.sender_id, GameResult.recipient_id)
            .where(GameResult.room_id == room_db_id, GameResult.sender_id.isnot(None),
                   GameResult.recipient_id.isnot(None)))
        return {(sender_id, recipient_id) for sender_id, recipient_id in result.all()}

    async def get_given(self, room_number: int, santa_id: int) -> GameResult | None:
        """The result in which the user is the Santa, with the recipient loaded."""
        result = await self.session.execute(
            select(GameResult).join(Room)
            .filter(Room.number == room_number, GameResult.sender_id == santa_id)
            .options(selectinload(GameResult.recipient))
        )
        return result.scalars().first()

    async def get_received(self, room_number: int, recipient_id: int) -> GameResult | None:
        """The result in which the user is the recipient, with the Santa loaded."""
        result = await self.session.execute(
            select(GameResult).join(Room)
            .filter(Room.number == room_number, GameResult.recipient_id == recipient_id)
            .options(selectinload(GameResult.sender))
        )
        return result.scalars().first()

    async def gift_progress(self, room_number: int) -> tuple[int, int, int]:
        """(results, gifts marked as sent, gifts marked as received) of the room."""
        result = await self.session.execute(
            select(func.count(GameResult.id), func.count(GameResult.sent_at), func.count(GameResult.received_at))
            .join(Room).filter(Room.number == room_number)
        )
        total, sent, received = result.one()
        return total, sent, received

    async def mark(self, result: GameResult, field: str) -> None:
        """Set sent_at, received_at or thanked_at of the result to now."""
        setattr(result, field, datetime.now(timezone.utc))
        await self.session.commit()

    async def unmark(self, result: GameResult, *fields: str) -> None:
        """Take a mark back: it was made by mistake."""
        for field in fields:
            setattr(result, field, None)
        await self.session.commit()

    async def set_tracking(self, result: GameResult, tracking: str) -> None:
        """A parcel with a tracking number is sent: the gift is marked too."""
        result.tracking = tracking
        result.sent_at = result.sent_at or datetime.now(timezone.utc)
        await self.session.commit()

    async def save_draw(self, room: Room, pairs: list[tuple[int, int]]) -> None:
        """
        Store the (sender_id, recipient_id) pairs of a draw and close the
        room in one transaction: either the whole draw is stored or none.
        draw_at stays set until the results are sent (finish_draw).
        """
        self.session.add_all(
            GameResult(room_id=room.id, sender_id=sender_id, recipient_id=recipient_id)
            for sender_id, recipient_id in pairs
        )
        room.is_closed = True
        room.closed_at = datetime.now(timezone.utc)
        room.draw_at = room.draw_at or room.closed_at
        await self.session.commit()

    async def finish_draw(self, room_db_id: int) -> None:
        """The results were sent, the owner was told: there is nothing left to go on with."""
        await self.session.execute(update(Room).where(Room.id == room_db_id).values(draw_at=None))
        await self.session.commit()

    async def mark_delivered(self, room_db_id: int, sender_ids: list[int]) -> None:
        """The Santas sender_ids of the room (rooms.id) got the result of the draw now."""
        if not sender_ids:
            return
        await self.session.execute(
            update(GameResult)
            .where(GameResult.room_id == room_db_id, GameResult.sender_id.in_(sender_ids),
                   GameResult.result_delivered_at.is_(None))
            .values(result_delivered_at=datetime.now(timezone.utc))
        )
        await self.session.commit()

    async def undelivered_of(self, santa_id: int) -> list[GameResult]:
        """
        The results the Santa did not get, with the room and the recipient
        loaded. A draw still being sent (draw_at) is not among them.
        """
        result = await self.session.execute(
            select(GameResult).join(Room)
            .filter(GameResult.sender_id == santa_id, GameResult.result_delivered_at.is_(None),
                    Room.draw_at.is_(None))
            .options(selectinload(GameResult.room), selectinload(GameResult.recipient))
            .order_by(GameResult.id)
        )
        return list(result.scalars().all())

    async def undelivered_santas(self) -> list[int]:
        """The Santas a finished draw did not reach."""
        result = await self.session.execute(
            select(GameResult.sender_id).distinct().join(Room)
            .filter(GameResult.result_delivered_at.is_(None), GameResult.sender_id.isnot(None),
                    Room.draw_at.is_(None))
        )
        return list(result.scalars().all())

    async def undelivered_count(self, room_number: int) -> int:
        """The Santas of the room who did not get their result."""
        result = await self.session.execute(
            select(func.count(GameResult.id)).join(Room)
            .filter(Room.number == room_number, GameResult.result_delivered_at.is_(None),
                    GameResult.sender_id.isnot(None))
        )
        return result.scalar_one()

    async def get_room_id_count(self, room_id: int) -> int:
        """The number of draw results of the room with the number room_id."""
        result = await self.session.execute(
            select(func.count(GameResult.id))
            .join(Room)
            .filter(Room.number == room_id)
        )
        return result.scalar_one()

    async def get_sender(self, room_id: int, user_id: int) -> User | None:
        """Get result for specific user"""
        results = await self.session.execute(
            select(GameResult)
            .filter_by(recipient_id=user_id)
            .join(Room)
            .filter_by(number=room_id)
            .options(selectinload(GameResult.sender))
        )
        result = results.scalars().first()
        if not result:
            return None
        return result.sender