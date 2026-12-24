"""
Two days before the gift day every Santa of the room is reminded about the
gift, with the recipient's name under a spoiler. The day after it the
recipients who have not marked the gift as received are asked about it, and
the owner learns who they are.
"""
import logging
from datetime import date, datetime, time, timedelta

import pytz
from sqlalchemy import select

from app.bot.communication.telegram_messaging import broadcaster
from app.bot.formatting import format_html
from app.bot.handlers.formatters import EXCHANGE_DATE_FORMAT, get_full_name
from app.bot.keyboards.common import generate_inline_keyboard
from app.bot.languages.loader import language_return_dataclass
from app.core.database.models import Room, User
from app.core.database.repo.game_result import GameResultRepo
from app.core.database.repo.rooms import RoomRepo
from app.core.database.sessions import get_session
from app.core.redis import get_redis_client
from app.core.scheduler.operations import EXCHANGE, FOLLOWUP, TaskScheduler, room_task_id

logger = logging.getLogger(__name__)

EXCHANGE_REMINDER_LEAD = timedelta(days=2)
FOLLOWUP_DELAY = timedelta(days=1)
# the messages come at noon of its day, in the timezone of the owner
EXCHANGE_REMINDER_TIME = time(12, 0)


def schedule_exchange_reminder(room_number: int, exchange_date: date, timezone_name: str | None) -> None:
    """Replace the messages about the gift day of the room, before and after it; a moment already past gets none."""
    remove_exchange_reminder(room_number)
    _schedule(EXCHANGE, send_exchange_reminder, room_number, exchange_date,
              exchange_date - EXCHANGE_REMINDER_LEAD, timezone_name)
    _schedule(FOLLOWUP, send_exchange_followup, room_number, exchange_date,
              exchange_date + FOLLOWUP_DELAY, timezone_name)


def _schedule(kind: str, job, room_number: int, exchange_date: date, day: date, timezone_name: str | None) -> None:
    send_at = datetime.combine(day, EXCHANGE_REMINDER_TIME)
    if timezone_name:
        timezone = pytz.timezone(timezone_name)
        send_at = timezone.localize(send_at)
        now = datetime.now(timezone)
    else:
        now = datetime.now()
    if send_at > now:
        TaskScheduler().add_task(task_func=job, date_time=send_at, task_id=room_task_id(room_number, kind),
                                 room_number=room_number, exchange_date=exchange_date.isoformat())


async def schedule_missing_followups() -> None:
    """At startup: the gift days chosen before the bot asked about the gifts after them."""
    async with get_session() as session:
        rooms = (await session.execute(
            select(Room, User.timezone).outerjoin(User, User.user_id == Room.owner_id)
            .where(Room.exchange_date >= date.today() - FOLLOWUP_DELAY))).all()
    for room, timezone_name in rooms:
        if not TaskScheduler().get_task(room_task_id(room.number, FOLLOWUP)):
            _schedule(FOLLOWUP, send_exchange_followup, room.number, room.exchange_date,
                      room.exchange_date + FOLLOWUP_DELAY, timezone_name)


def remove_exchange_reminder(room_number: int) -> None:
    for kind in (EXCHANGE, FOLLOWUP):
        if task := TaskScheduler().get_task(room_task_id(room_number, kind)):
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


async def send_exchange_followup(room_number: int, exchange_date: str) -> None:
    """
    The job of the day after the gift day: "has the gift come?" to everyone
    who has not marked it, and their names to the owner. Nobody is told
    anything when all the gifts are received.
    """
    redis_client = get_redis_client()
    async with get_session() as session:
        room = await RoomRepo(session).get(room_number)
        if room is None or room.exchange_date is None or room.exchange_date.isoformat() != exchange_date:
            logger.info(f'The question about the gifts of the room [{room_number}] was skipped: the day changed.')
            return
        waiting = [pair.recipient for pair in await GameResultRepo(session).get_room_pairs(room_number)
                   if pair.recipient is not None and pair.received_at is None]
        owner = await session.get(User, room.owner_id) if room.owner_id else None

    messages = []
    for recipient in waiting:
        lang = await language_return_dataclass(redis_client, recipient.language)
        messages.append({
            'user_id': recipient.user_id,
            'text': format_html(lang.messages.rooms_menu.exchange_date.followup_recipient, room_name=room.name),
            'reply_markup': generate_inline_keyboard({
                lang.buttons.room_menu.user_room_buttons.gift_received: f'room_gift-received_{room.number}',
                lang.buttons.room_menu.subscribe.to_room: f'room_menu_{room.number}',
            }),
        })
    if waiting and owner is not None:
        lang = await language_return_dataclass(redis_client, owner.language)
        names = '\n'.join(f'• {get_full_name(user) or lang.formatter.name_is_not_specified}' for user in waiting)
        messages.append({
            'user_id': owner.user_id,
            'text': format_html(lang.messages.rooms_menu.exchange_date.followup_owner,
                                room_name=room.name, names=names),
            'reply_markup': generate_inline_keyboard(
                {lang.buttons.room_menu.subscribe.to_room: f'room_menu_{room.number}'}),
        })
    logger.info(f'The gifts of the room [{room_number}] after the gift day: {len(waiting)} not marked as received.')
    await broadcaster(messages)
