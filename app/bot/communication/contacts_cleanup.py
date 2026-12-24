"""
Every night the addresses and the phones nobody needs any more are deleted.
After how many days, the administrator sets in the panel; 0 (the default)
means never. The users are told, so that they fill them in for the next game.
"""
import logging

from app.bot.communication.telegram_messaging import broadcaster
from app.bot.keyboards.common import generate_inline_keyboard
from app.bot.languages.loader import language_return_dataclass
from app.core.database.repo.admin_log import AdminLogRepo
from app.core.database.repo.contacts import ContactsRepo
from app.core.database.repo.settings import CONTACTS_DAYS, SettingsRepo
from app.core.database.sessions import get_session
from app.core.redis import get_redis_client
from app.core.scheduler import scheduler

logger = logging.getLogger(__name__)

JOB_ID = 'contacts-cleanup'
# the hour of the server's timezone
HOUR = 4


def schedule_contacts_cleanup() -> None:
    scheduler.add_job(delete_old_contacts, 'cron', hour=HOUR, id=JOB_ID, replace_existing=True)


async def delete_old_contacts() -> int:
    """The nightly job; returns how many users it was done for."""
    async with get_session() as session:
        days = await SettingsRepo(session).get_int(CONTACTS_DAYS)
        users = await ContactsRepo(session).delete_old(days)
        if not users:
            return 0
        logger.info(f'The address and the phone of {len(users)} users were deleted: no game for {days} days')
        await AdminLogRepo(session).add(None, 'contacts_deleted', details=len(users))

    notices = []
    for user_id, language in users:
        lang = await language_return_dataclass(get_redis_client(), language)
        notices.append({
            'user_id': user_id,
            'text': lang.messages.profile_menu.delete_information.auto_deleted,
            'reply_markup': generate_inline_keyboard({lang.buttons.main_menu.user_profile: 'menu_user_profile'}),
        })
    await broadcaster(notices)
    return len(users)
