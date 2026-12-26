"""
The draw of a room: scheduled, moved or cancelled, by the owner in the bot or
by an administrator in the panel. The draw itself is
app.bot.communication.result_mailing, where the stored jobs look for it.
"""
import logging
from datetime import date, datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.communication.draw_reminder import schedule_draw_reminder
from app.bot.communication.exchange_reminder import remove_exchange_reminder
from app.bot.communication.result_mailing import send_result_of_game
from app.bot.dates import show_date
from app.bot.formatters import exchange_date_line
from app.bot.formatting import format_html
from app.bot.keyboards.common import generate_inline_keyboard
from app.bot.languages.loader import translation
from app.bot.utils import to_user_timezone
from app.core.database.models import Room
from app.core.database.repo.rooms import RoomRepo
from app.core.scheduler.operations import REMINDER, TaskScheduler, room_task_id

logger = logging.getLogger(__name__)


async def set_draw(session: AsyncSession, room: Room, draw_at: datetime, draw_day: date,
                   owner_id: int | None) -> tuple[date | None, list[dict]]:
    """
    Schedule the draw of an open room or move it, with its reminder. draw_day
    is the day of the draw for the owner: a gift day before it is reset.
    Returns that reset gift day and the notices for the members but the owner.
    """
    task = TaskScheduler().get_task(task_id=room.number)
    previous_draw_at = task.next_run_time if task else None
    # the database first: a job lost after it is restored from draw_at (draw_recovery)
    await RoomRepo(session).update(room.number, started_at=datetime.now(),
                                   draw_at=draw_at.astimezone(timezone.utc))
    TaskScheduler().remove_task(room.number)
    job = TaskScheduler().add_task(
        task_func=send_result_of_game,
        date_time=draw_at,
        task_id=room.number,
        room_number=room.number,
    )
    schedule_draw_reminder(room.number, job.next_run_time)
    logger.info(f'The draw of the room [{room.number}] is set to {job.next_run_time}'
                + (f', it was {previous_draw_at}' if previous_draw_at else ''))

    reset_gift_day = None
    if room.exchange_date and room.exchange_date < draw_day:
        # the gifts cannot be given before the draw
        reset_gift_day = room.exchange_date
        await RoomRepo(session).update(room.number, exchange_date=None)
        remove_exchange_reminder(room.number)
        logger.info(f'The gift day of the room [{room.number}] is reset: {reset_gift_day} is before the draw')
    return reset_gift_day, await _draw_notices(session, room, owner_id, job.next_run_time, previous_draw_at)


async def cancel_draw(session: AsyncSession, room_number: int) -> bool:
    """Remove the scheduled draw and its reminder; False when there is none."""
    if not TaskScheduler().get_task(room_number):
        return False
    # the database first: a draw without its job is restored while draw_at is set
    await RoomRepo(session).update(room_number, draw_at=None)
    TaskScheduler().remove_task(room_number)
    TaskScheduler().remove_task(room_task_id(room_number, REMINDER))
    logger.info(f'The draw of the room [{room_number}] was cancelled')
    return True


async def _draw_notices(session: AsyncSession,
                        room,
                        owner_id: int | None,
                        draw_at: datetime,
                        previous_draw_at: datetime | None) -> list[dict]:
    """
    The draw day for every member but the owner, in the member's language
    and timezone; only the day, the time inside the range stays a surprise.
    A member whose day did not change is not told again.
    """
    notices = []
    for member in await RoomRepo(session).get_list_members(room.number):
        if member.user_id == owner_id:
            continue
        day = to_user_timezone(draw_at, member.timezone).date()
        if previous_draw_at and to_user_timezone(previous_draw_at, member.timezone).date() == day:
            continue
        member_lang = translation(member.language)
        texts = member_lang.messages.game_menu.start_game
        if previous_draw_at:
            template = texts.draw_rescheduled_notice
        elif room.gifts_are_sent:
            template = texts.draw_scheduled_notice
        else:
            template = texts.draw_scheduled_notice_in_person
        text = format_html(template, room_name=room.name, date=show_date(day))
        if exchange := exchange_date_line(room, member_lang):
            text += f'\n\n{exchange}'
        notices.append({
            'user_id': member.user_id,
            'text': text,
            'reply_markup': generate_inline_keyboard(
                {member_lang.buttons.room_menu.subscribe.to_room: f'room_menu_{room.number}'}),
        })
    return notices
