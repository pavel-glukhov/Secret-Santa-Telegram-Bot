from collections import Counter
from datetime import datetime, timedelta, timezone

from sqlalchemy import distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.models import Donation, GameResult, Room, User


# an ordinary draw is over by then, results sent to a big room included
OVERDUE_AFTER = timedelta(minutes=5)


def _local_day(moment: datetime):
    return (moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).astimezone().date()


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

    async def state(self) -> dict[str, int]:
        """The numbers for the monitoring: what is there now and what is stuck."""
        now = datetime.now(timezone.utc)
        users = (await self.session.execute(select(
            func.count(User.user_id),
            func.count(User.user_id).filter(User.is_active.isnot(False), User.banned_at.is_(None)),
        ))).one()
        rooms = (await self.session.execute(select(
            func.count(Room.id),
            func.count(Room.id).filter(Room.is_closed.isnot(True)),
            # draw_at is emptied when the results have been sent
            func.count(Room.id).filter(Room.draw_at < now - OVERDUE_AFTER),
        ))).one()
        undelivered = await self.session.scalar(
            select(func.count(GameResult.id)).join(Room)
            .where(GameResult.result_delivered_at.is_(None), GameResult.sender_id.isnot(None),
                   Room.draw_at.is_(None)))
        return {
            'users_active': users[1], 'users_unreachable': users[0] - users[1],
            'rooms_open': rooms[1], 'rooms_closed': rooms[0] - rooms[1],
            'draws_overdue': rooms[2], 'results_undelivered': undelivered,
        }

    async def by_day(self, days: int) -> list[dict]:
        """New users, new rooms and draws of each of the last `days` days (the server's timezone), today last."""
        today = datetime.now().date()
        first = today - timedelta(days=days - 1)
        # a day more than needed: the database may keep another timezone
        since = datetime.now(timezone.utc) - timedelta(days=days + 1)
        draws = (select(func.min(GameResult.assigned_at).label('at')).group_by(GameResult.room_id)).subquery()
        counts = {}
        for name, moment in (('users', User.registered_at), ('rooms', Room.created_at), ('draws', draws.c.at)):
            moments = (await self.session.execute(select(moment).where(moment >= since))).scalars()
            counts[name] = Counter(_local_day(value) for value in moments)
        return [{'date': day.isoformat(), **{name: counter[day] for name, counter in counts.items()}}
                for day in (first + timedelta(days=n) for n in range(days))]

    async def active_user_ids(self) -> list[int]:
        """Users the bot can write to: those who have not blocked it and are not blocked by an administrator."""
        result = await self.session.execute(
            select(User.user_id).where(User.is_active.isnot(False), User.banned_at.is_(None))
            .order_by(User.user_id))
        return list(result.scalars().all())
