from typing import Sequence, Tuple, Union

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.models import Room, User


class UserRepo:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_or_create(self, user_id, **kwargs) -> Tuple[User, bool]:
        """
        Get or create user's record in database
        :param user_id:
        :param kwargs:
        :return: [User Instance, Bool: Created - True, else False]
        """
        result = await self.session.execute(
            select(User).filter(User.user_id == user_id)
        )
        user = result.scalar_one_or_none()
        if user is None:
            instance = User(user_id=user_id, **kwargs)
            self.session.add(instance)
            await self.session.commit()
            return instance, True
        return user, False

    async def get_user_or_none(self,
                               user: Union[int, str]
                               ) -> Union[User, None]:
        """
        Get or do nothing
        :param user:
        :return: User instance or None
        """
        if isinstance(user, int):
            return await self.session.get(User, user)
        # Telegram usernames are case-insensitive
        result = await self.session.execute(
            select(User).filter(func.lower(User.username) == user.lower())
        )
        return result.scalar_one_or_none()

    async def sync_username(self, user_id: int, username: str) -> None:
        """
        Store the current Telegram username of the user. Usernames can be
        changed and then taken by someone else: the stale copy of another
        user is cleared first (users.username is unique).
        """
        user = await self.session.get(User, user_id)
        if user is None or user.username == username:
            return
        await self.session.execute(
            update(User)
            .filter(func.lower(User.username) == username.lower(), User.user_id != user_id)
            .values(username=None)
        )
        user.username = username
        await self.session.commit()

    async def update_user(self, user_id: int, **kwargs) -> None:
        """
        Update any field of user instance
        """
        await self.session.execute(
            update(User).filter_by(user_id=user_id).values(**kwargs)
        )
        await self.session.commit()

    async def list_rooms_where_owner(self, user: User) -> Sequence[Room]:
        """
        Get list of rooms where user is owner
        """
        result = await self.session.execute(
            select(Room).filter_by(owner_id=user.user_id)
        )
        return result.scalars().all()

    async def is_room_owner(self, user: User, room_number) -> bool:
        """
        Check if user is owner of room
        """
        result = await self.session.execute(
            select(Room.id).filter_by(number=room_number, owner_id=user.user_id)
        )
        return result.first() is not None

    async def disable_user(self, user_id: int) -> None:
        """
        Disable user
        """
        await self.update_user(user_id, is_active=False)

    async def enable_user(self, user_id: int) -> None:
        """
        Enable user
        """
        await self.update_user(user_id, is_active=True)

    async def delete_user(self, user_id: int) -> None:
        """
        Delete user
        """
        user = await self.session.get(User, user_id)
        if user:
            await self.session.delete(user)
            await self.session.commit()

    async def get_user_language(self, user_id):
        """
        Get user's language
        """
        result = await self.session.execute(
            select(User.language).filter(User.user_id == user_id)
        )
        return result.scalar_one_or_none()