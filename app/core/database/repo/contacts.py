"""
Old addresses and phones. They are needed while a game is on; when a user has
no open room and the last game ended long ago, they only wait to leak.
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.models import Room, User, rooms_users


class ContactsRepo:
    def __init__(self, session: AsyncSession):
        self.session = session

    @staticmethod
    def _old(days: int) -> tuple:
        """
        The user has an address or a phone; both were entered more than `days`
        ago; every room of the user is closed, and its draw and gift day are
        more than `days` ago.
        """
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        needed = (select(rooms_users.c.user_id)
                  .join(Room, Room.id == rooms_users.c.room_id)
                  .where(rooms_users.c.user_id == User.user_id,
                         or_(Room.is_closed.isnot(True),
                             func.coalesce(Room.closed_at, Room.created_at) >= cutoff,
                             Room.exchange_date >= cutoff.date()))
                  .exists())
        return (or_(User.encrypted_address.is_not(None), User.encrypted_number.is_not(None)),
                func.coalesce(User.contacts_updated_at, User.registered_at) < cutoff,
                ~needed)

    async def count_old(self, days: int) -> int:
        """How many users would lose the address and the phone now; 0 days: nobody, it means never."""
        if days <= 0:
            return 0
        return (await self.session.execute(
            select(func.count()).select_from(User).where(*self._old(days)))).scalar_one()

    async def delete_old(self, days: int) -> list[tuple[int, str | None]]:
        """Delete them; (user id, language) of the users."""
        if days <= 0:
            return []
        rows = (await self.session.execute(
            update(User).where(*self._old(days))
            .values(encrypted_address=None, encrypted_number=None, contacts_updated_at=None)
            .returning(User.user_id, User.language)
            .execution_options(synchronize_session=False))).all()
        await self.session.commit()
        return [(user_id, language) for user_id, language in rows]
