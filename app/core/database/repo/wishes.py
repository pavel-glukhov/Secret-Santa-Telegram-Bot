import logging

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.models import Room, User, WishRoom

logger = logging.getLogger(__name__)


class WishRepo:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get(self, user_id: int, room_number: int) -> str | None:
        """
        Get user's wish for a specific room

        :param user_id: Telegram user ID of the user
        :param room_number: Room number
        :return: User's wish (str) or None if not found
        """
        try:
            result = await self.session.execute(
                select(WishRoom.wish)
                .join(User, WishRoom.user_id == User.user_id)
                .join(Room, WishRoom.room_id == Room.id)
                .filter(User.user_id == user_id, Room.number == room_number)
            )
            wish = result.scalar_one_or_none()

            if wish is None:
                logger.warning(f"No wish found for user {user_id} in room {room_number}")
                return None

            return wish
        except SQLAlchemyError as e:
            logger.error(f"SQLAlchemy error while fetching wish for user {user_id} in room {room_number}: {e}",
                         exc_info=True)
            raise

    async def get_room_wishes(self, room_number: int) -> dict[int, str]:
        """Wishes of the members of the room with this number, by user id."""
        result = await self.session.execute(
            select(WishRoom.user_id, WishRoom.wish)
            .join(Room, WishRoom.room_id == Room.id)
            .filter(Room.number == room_number)
        )
        return {user_id: wish for user_id, wish in result.all()}

    async def create_or_update_wish_for_room(self,
                                             wish: str,
                                             user_id: int,
                                             room_number: int) -> None:
        """
        Create or update a wish for a specific room

        :param wish: Wish text
        :param user_id: Telegram user ID of the user
        :param room_number: Room number
        """
        user_result = await self.session.execute(
            select(User).filter_by(user_id=user_id)
        )
        user = user_result.scalar_one_or_none()

        room_result = await self.session.execute(
            select(Room).filter_by(number=int(room_number))
        )
        room = room_result.scalar_one_or_none()

        if user and room:
            wish_result = await self.session.execute(
                select(WishRoom).filter_by(user_id=user.user_id, room_id=room.id)
            )
            existing_wish = wish_result.scalar_one_or_none()

            if existing_wish:
                existing_wish.wish = wish
            else:
                new_wish = WishRoom(user=user,
                                    room=room,
                                    wish=wish)
                self.session.add(new_wish)

            await self.session.commit()

    async def delete(self, user_id: int, room_number: int) -> None:
        """
        Delete user's wish for a specific room

        :param user_id: Telegram user ID of the user
        :param room_number: Room number
        """
        result = await self.session.execute(
            select(WishRoom)
            .join(Room, WishRoom.room_id == Room.id)
            .filter(WishRoom.user_id == user_id, Room.number == room_number)
        )
        user_wish_in_room = result.scalar_one_or_none()

        if user_wish_in_room:
            await self.session.delete(user_wish_in_room)
            await self.session.commit()
