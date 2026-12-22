"""
Users and rooms for the admin panel. Only what an administrator needs to
answer a question about the bot: no addresses, phones, wishes or pairs.
"""
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.models import GameResult, Room, User, rooms_users

LIMIT = 30


def _like(query: str) -> str:
    escaped = query.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
    return f'%{escaped}%'


class AdminSearchRepo:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def users(self, query: str = '', limit: int = LIMIT) -> list[dict]:
        """Users whose id is the query or whose username or name contains it; the newest without a query."""
        rooms = (select(rooms_users.c.user_id, func.count().label('rooms'))
                 .group_by(rooms_users.c.user_id).subquery())
        statement = (select(User, func.coalesce(rooms.c.rooms, 0))
                     .outerjoin(rooms, rooms.c.user_id == User.user_id))
        query = query.strip().lstrip('@')
        if query:
            like = _like(query)
            conditions = [User.username.ilike(like, escape='\\'), User.first_name.ilike(like, escape='\\'),
                          User.last_name.ilike(like, escape='\\')]
            if query.isdigit():
                conditions.append(User.user_id == int(query))
            statement = statement.where(or_(*conditions))
        statement = statement.order_by(User.registered_at.desc(), User.user_id.desc()).limit(limit)
        return [{
            'user_id': user.user_id,
            'username': user.username,
            'name': ' '.join(part for part in (user.first_name, user.last_name) if part) or None,
            'language': user.language,
            'active': user.is_active is not False,
            'superuser': bool(user.is_superuser),
            'registered_at': user.registered_at.isoformat() if user.registered_at else None,
            'rooms': count,
        } for user, count in (await self.session.execute(statement)).all()]

    async def rooms(self, query: str = '', limit: int = LIMIT) -> list[dict]:
        """Rooms whose number is the query or whose name contains it; the newest without a query."""
        members = (select(rooms_users.c.room_id, func.count().label('members'))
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
        query = query.strip().lstrip('#')
        if query:
            conditions = [Room.name.ilike(_like(query), escape='\\')]
            if query.isdigit():
                conditions.append(Room.number == int(query))
            statement = statement.where(or_(*conditions))
        statement = statement.order_by(Room.created_at.desc(), Room.id.desc()).limit(limit)
        return [{
            'number': room.number,
            'name': room.name,
            'budget': room.budget,
            'owner': ({'user_id': owner.user_id, 'username': owner.username,
                       'name': ' '.join(p for p in (owner.first_name, owner.last_name) if p) or None}
                      if owner else None),
            'owner_plays': room.owner_plays is not False,
            'delivery_mode': room.delivery_mode,
            'members': member_count,
            'closed': bool(room.is_closed),
            'drawn': pairs > 0,
            'pairs': pairs,
            'sent': sent,
            'received': received,
            'revealed': room.revealed_at is not None,
            'created_at': room.created_at.isoformat() if room.created_at else None,
            'exchange_date': room.exchange_date.isoformat() if room.exchange_date else None,
        } for room, owner, member_count, pairs, sent, received in (await self.session.execute(statement)).all()]
