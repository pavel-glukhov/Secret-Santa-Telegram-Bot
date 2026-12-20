"""A message of the administrator to every active user."""
import logging

from app.bot.communication.telegram_messaging import SendStats, send_message
from app.core.database.repo.users import UserRepo
from app.core.database.sessions import get_session

logger = logging.getLogger(__name__)


async def send_broadcast(user_ids: list[int], text: str) -> dict[str, int]:
    """
    Send text (HTML) to the users one after another: the broadcast takes one
    slot of the limiter at a time, so draw results sent meanwhile are not
    queued behind thousands of its messages. The users who blocked the bot
    are disabled. Returns the counts of delivered, blocked and failed.
    """
    stats = SendStats()
    for user_id in user_ids:
        stats.add(user_id, await send_message(user_id, text))

    if stats.blocked_ids:
        async with get_session() as session:
            users = UserRepo(session)
            for user_id in stats.blocked_ids:
                await users.disable_user(user_id)
    logger.info(f'Broadcast finished: delivered {stats.delivered}, blocked {stats.blocked}, failed {stats.failed}')
    return {'delivered': stats.delivered, 'blocked': stats.blocked, 'failed': stats.failed}
