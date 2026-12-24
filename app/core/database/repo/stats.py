from datetime import datetime, timedelta, timezone

from sqlalchemy import distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.models import Donation, GameResult, Room, User


class StatsRepo:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def collect(self) -> dict[str, int]:
        """Counts of users, rooms and draws for /stats."""
        week_ago = datetime.now(timezone.utc) - timedelta(days=7)
        users = (await self.session.execute(select(
            func.count(User.user_id),
            func.count(User.user_id).filter(User.is_active.isnot(False)),
            func.count(User.user_id).filter(User.registered_at >= week_ago),
        ))).one()
        rooms = (await self.session.execute(select(
            func.count(Room.id),
            func.count(Room.id).filter(Room.is_closed.isnot(True)),
        ))).one()
        results = (await self.session.execute(select(
            func.count(distinct(GameResult.room_id)),
            func.count(GameResult.id),
            func.count(GameResult.sent_at),
            func.count(GameResult.received_at),
        ))).one()
        donations = (await self.session.execute(select(
            func.coalesce(func.sum(Donation.amount), 0), func.count(Donation.id),
        ).where(Donation.refunded_at.is_(None)))).one()
        return {
            'users': users[0], 'active': users[1], 'new_users': users[2],
            'rooms': rooms[0], 'open_rooms': rooms[1],
            'drawn_rooms': results[0], 'players': results[1], 'sent': results[2], 'received': results[3],
            'stars': int(donations[0]), 'donations': donations[1],
        }

    async def active_user_ids(self) -> list[int]:
        """Users the bot can write to: those who have not blocked it and are not blocked by an administrator."""
        result = await self.session.execute(
            select(User.user_id).where(User.is_active.isnot(False), User.banned_at.is_(None))
            .order_by(User.user_id))
        return list(result.scalars().all())
