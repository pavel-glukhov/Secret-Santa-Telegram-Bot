"""
Two days before the gift day every Santa of the room is reminded about the
gift, with the recipient's name under a spoiler.
"""
import logging
from datetime import date, datetime, time, timedelta

import pytz

from app.bot.communication.telegram_messaging import broadcaster
from app.bot.formatting import format_html
from app.bot.handlers.formatters import EXCHANGE_DATE_FORMAT, get_full_name
from app.bot.keyboards.common import generate_inline_keyboard
from app.bot.languages.loader import language_return_dataclass
from app.core.database.repo.game_result import GameResultRepo
from app.core.database.repo.rooms import RoomRepo
from app.core.database.sessions import get_session
from app.core.redis import get_redis_client
from app.core.scheduler.operations import EXCHANGE, TaskScheduler, room_task_id

logger = logging.getLogger(__name__)

EXCHANGE_REMINDER_LEAD = timedelta(days=2)
# the reminder comes at noon of its day, in the timezone of the owner
EXCHANGE_REMINDER_TIME = time(12, 0)


def schedule_exchange_reminder(room_number: int, exchange_date: date, timezone_name: str | None) -> None:
    """Replace the gift day reminder of the room; a moment already past gets none."""
    remove_exchange_reminder(room_number)
    remind_at = datetime.combine(exchange_date - EXCHANGE_REMINDER_LEAD, EXCHANGE_REMINDER_TIME)
    if timezone_name:
        timezone = pytz.timezone(timezone_name)
        remind_at = timezone.localize(remind_at)
        now = datetime.now(timezone)
    else:
        now = datetime.now()
    if remind_at > now:
        TaskScheduler().add_task(task_func=send_exchange_reminder, date_time=remind_at,
                                 task_id=room_task_id(room_number, EXCHANGE),
                                 room_number=room_number, exchange_date=exchange_date.isoformat())


def remove_exchange_reminder(room_number: int) -> None:
    if task := TaskScheduler().get_task(room_task_id(room_number, EXCHANGE)):
        task.remove()


async def send_exchange_reminder(room_number: int, exchange_date: str) -> None:
    """
    The reminder job. Nothing is sent when the room is gone, its gift day
    changed meanwhile, or the draw has not taken place yet.
    """
    redis_client = get_redis_client()
    async with get_session() as session:
        room = await RoomRepo(session).get(room_number)
        if room is None or room.exchange_date is None or room.exchange_date.isoformat() != exchange_date:
            logger.info(f'The gift day reminder for the room [{room_number}] was skipped: the day changed.')
            return
        pairs = await GameResultRepo(session).get_room_pairs(room_number)
        if not pairs:
            logger.info(f'The gift day reminder for the room [{room_number}] was skipped: no draw yet.')
            return

        day = room.exchange_date.strftime(EXCHANGE_DATE_FORMAT)
        messages = []
        for pair in pairs:
            if pair.sender is None or pair.recipient is None:
                continue
            lang = await language_return_dataclass(redis_client, pair.sender.language)
            texts = lang.messages.rooms_menu.exchange_date
            messages.append({
                'user_id': pair.sender.user_id,
                'text': format_html(texts.reminder_mail if room.gifts_are_sent else texts.reminder_in_person,
                                    room_name=room.name, date=day,
                                    full_name=get_full_name(pair.recipient) or lang.formatter.name_is_not_specified),
                'reply_markup': generate_inline_keyboard(
                    {lang.buttons.room_menu.subscribe.to_room: f'room_menu_{room.number}'}),
            })

    logger.info(f'The gift day reminder for the room [{room_number}]: {len(messages)} Santas.')
    await broadcaster(messages)
