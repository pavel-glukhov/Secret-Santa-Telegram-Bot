"""
Users and rooms for the admin panel. Only what an administrator needs to
answer a question about the bot: no addresses, phones, wishes or pairs.
"""
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.models import Donation, GameResult, Room, User, rooms_users

LIMIT = 30
# the rooms shown with one user
USER_ROOMS_LIMIT = 100
# the largest values of the columns: PostgreSQL refuses a query with a larger number
MAX_USER_ID = 2 ** 63 - 1
MAX_ROOM_NUMBER = 2 ** 31 - 1


def _like(query: str) -> str:
    escaped = query.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
    return f'%{escaped}%'


def _number(query: str, maximum: int) -> int | None:
    """The query as a number the column can hold; None when it is not one."""
    if not query.isdecimal():
        return None
    number = int(query)
    return number if number <= maximum else None


def full_name(user: User) -> str | None:
    return ' '.join(part for part in (user.first_name, user.last_name) if part) or None


def _person(user: User | None) -> dict | None:
    return {'user_id': user.user_id, 'username': user.username, 'name': full_name(user)} if user else None


class AdminSearchRepo:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def users(self, query: str = '', limit: int = LIMIT, offset: int = 0) -> list[dict]:
        """Users whose id is the query or whose username or name contains it; the newest without a query."""
        conditions = []
        query = query.strip().lstrip('@')
        if query:
            like = _like(query)
            conditions = [User.username.ilike(like, escape='\\'), User.first_name.ilike(like, escape='\\'),
                          User.last_name.ilike(like, escape='\\')]
            if (user_id := _number(query, MAX_USER_ID)) is not None:
                conditions.append(User.user_id == user_id)
        return await self._users(conditions, limit, offset)

    async def user(self, user_id: int) -> dict | None:
        found = await self._users([User.user_id == user_id], 1, 0)
        return found[0] if found else None

    async def _users(self, conditions: list, limit: int, offset: int) -> list[dict]:
        """Users matching any of the conditions, all of them without conditions."""
        rooms = (select(rooms_users.c.user_id, func.count().label('rooms'))
                 .group_by(rooms_users.c.user_id).subquery())
        statement = (select(User, func.coalesce(rooms.c.rooms, 0))
                     .outerjoin(rooms, rooms.c.user_id == User.user_id))
        if conditions:
            statement = statement.where(or_(*conditions))
        statement = statement.order_by(User.registered_at.desc(), User.user_id.desc()).limit(limit).offset(offset)
        return [{
            'user_id': user.user_id,
            'username': user.username,
            'name': full_name(user),
            'language': user.language,
            'active': user.is_active is not False,
            'superuser': bool(user.is_superuser),
            'banned': user.banned_at is not None,
            'registered_at': user.registered_at.isoformat() if user.registered_at else None,
            'rooms': count,
        } for user, count in (await self.session.execute(statement)).all()]

    async def rooms(self, query: str = '', limit: int = LIMIT, offset: int = 0) -> list[dict]:
        """Rooms whose number is the query or whose name contains it; the newest without a query."""
        conditions = []
        query = query.strip().lstrip('#')
        if query:
            conditions = [Room.name.ilike(_like(query), escape='\\')]
            if (number := _number(query, MAX_ROOM_NUMBER)) is not None:
                conditions.append(Room.number == number)
        return await self._rooms(conditions, limit, offset)

    async def room(self, number: int) -> dict | None:
        found = await self._rooms([Room.number == number], 1, 0)
        return found[0] if found else None

    async def rooms_of(self, user_id: int) -> list[dict]:
        """The rooms the user is a member of, the newest first."""
        member_of = select(rooms_users.c.room_id).where(rooms_users.c.user_id == user_id)
        return await self._rooms([Room.id.in_(member_of)], USER_ROOMS_LIMIT, 0)

    async def donations(self, limit: int = LIMIT, offset: int = 0) -> list[dict]:
        """The donations, the newest first; the donor is None when the account was deleted."""
        statement = (select(Donation, User).outerjoin(User, User.user_id == Donation.user_id)
                     .order_by(Donation.created_at.desc(), Donation.id.desc()).limit(limit).offset(offset))
        return [{
            'id': donation.id,
            'amount': donation.amount,
            'charge_id': donation.telegram_charge_id,
            'created_at': donation.created_at.isoformat() if donation.created_at else None,
            'refunded_at': donation.refunded_at.isoformat() if donation.refunded_at else None,
            'donor': _person(donor),
        } for donation, donor in (await self.session.execute(statement)).all()]

    async def _rooms(self, conditions: list, limit: int, offset: int) -> list[dict]:
        """Rooms matching any of the conditions, all of them without conditions."""
        # the players: an owner who only organizes is not counted
        members = (select(rooms_users.c.room_id, func.count().label('members'))
                   .join(Room, Room.id == rooms_users.c.room_id)
                   .where(or_(Room.owner_plays.isnot(False), Room.owner_id.is_(None),
                              rooms_users.c.user_id != Room.owner_id))
                   .group_by(rooms_users.c.room_id).subquery())
        results = (select(GameResult.room_id, func.count(GameResult.id).label('pairs'),
                          func.count(GameResult.sent_at).label('sent'),
                          func.count(GameResult.received_at).label('received'))
                   .group_by(GameResult.room_id).subquery())
        statement = (select(Room, User, func.coalesce(members.c.members, 0), func.coalesce(results.c.pairs, 0),
                            func.coalesce(results.c.sent, 0), func.coalesce(results.c.received, 0))
                     .outerjoin(User, User.user_id == Room.owner_id)
                     .outerjoin(members, members.c.room_id == Room.id)
                     .outerjoin(results, results.c.room_id == Room.id))
        if conditions:
            statement = statement.where(or_(*conditions))
        statement = statement.order_by(Room.created_at.desc(), Room.id.desc()).limit(limit).offset(offset)
        return [{
            'number': room.number,
            'name': room.name,
            'budget': room.budget,
            'owner': _person(owner),
            'owner_plays': room.owner_plays is not False,
            'delivery_mode': room.delivery_mode,
            'members': member_count,
            'closed': bool(room.is_closed),
            'pin': room.has_pin,
            'drawn': pairs > 0,
            'pairs': pairs,
            'sent': sent,
            'received': received,
            'revealed': room.revealed_at is not None,
            'created_at': room.created_at.isoformat() if room.created_at else None,
            'exchange_date': room.exchange_date.isoformat() if room.exchange_date else None,
        } for room, owner, member_count, pairs, sent, received in (await self.session.execute(statement)).all()]
