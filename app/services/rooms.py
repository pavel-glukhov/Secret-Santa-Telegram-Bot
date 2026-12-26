"""A room closed without a draw and opened again: by the owner, an administrator or for lack of players."""
import logging
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.repo.rooms import RoomRepo
from app.core.scheduler.operations import TaskScheduler

logger = logging.getLogger(__name__)


async def close_room(session: AsyncSession, room_number: int) -> None:
    """Its draw and reminders are removed; it can be opened again."""
    await RoomRepo(session).update(room_number, is_closed=True, closed_at=datetime.now(timezone.utc), draw_at=None)
    TaskScheduler().remove_room_tasks(room_number)
    logger.info(f'The room [{room_number}] was closed without a draw')


async def reopen_room(session: AsyncSession, room_number: int) -> None:
    """Only for a room without a draw: a second draw would mix its results with the first one."""
    await RoomRepo(session).update(room_number, is_closed=False, closed_at=None)
    logger.info(f'The room [{room_number}] was opened again')
