"""
A day before the draw the members who have not filled in everything their
Santa needs are reminded, and the owner learns how many players are ready.
"""
import logging
from datetime import datetime, timedelta, timezone

from app.bot.communication.result_mailing import MIN_PLAYERS
from app.bot.communication.telegram_messaging import broadcaster
from app.bot.formatting import format_html
from app.bot.handlers.formatters import get_full_name
from app.bot.keyboards.common import generate_inline_keyboard
from app.bot.languages.loader import language_return_dataclass
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.readiness import ADDRESS, NUMBER, WISH, missing_details
from app.core.database.repo.game_result import GameResultRepo
from app.core.database.repo.rooms import RoomRepo
from app.core.database.repo.wishes import WishRepo
from app.core.database.sessions import get_session
from app.core.redis import get_redis_client
from app.core.scheduler.operations import REMINDER, TaskScheduler, room_task_id

logger = logging.getLogger(__name__)

REMINDER_LEAD = timedelta(hours=24)


def schedule_draw_reminder(room_number: int, draw_at: datetime) -> None:
    """
    Replace the reminder of the room with one REMINDER_LEAD before draw_at
    (timezone-aware). A draw closer than that gets no reminder.
    """
    scheduler = TaskScheduler()
    task_id = room_task_id(room_number, REMINDER)
    if task := scheduler.get_task(task_id):
        task.remove()
    remind_at = draw_at - REMINDER_LEAD
    if remind_at > datetime.now(timezone.utc):
        scheduler.add_task(task_func=send_draw_reminder, date_time=remind_at,
                           task_id=task_id, room_number=room_number)


async def send_draw_reminder(room_number: int) -> None:
    """
    The reminder job. Nothing is sent when the room is gone or closed, or
    when the job runs late, after the draw time or once the draw is cancelled.
    """
    draw = TaskScheduler().get_task(room_task_id(room_number))
    if draw is None or draw.next_run_time is None or draw.next_run_time <= datetime.now(timezone.utc):
        logger.info(f'The reminder for the room [{room_number}] was skipped: no draw ahead.')
        return

    redis_client = get_redis_client()
    async with get_session() as session:
        room = await RoomRepo(session).get(room_number)
        if room is None or room.is_closed or await GameResultRepo(session).get_room_id_count(room_number) > 0:
            logger.info(f'The reminder for the room [{room_number}] was skipped: the room is not open.')
            return

        members = await RoomRepo(session).get_list_members(room_number)
        wishes = await WishRepo(session).get_room_wishes(room_number)
        # an owner who only organizes has nothing to fill in
        missing = {member.user_id: missing_details(member, wishes.get(member.user_id), room.gifts_are_sent)
                   if room.is_player(member.user_id) else [] for member in members}
        langs = {member.user_id: await language_return_dataclass(redis_client, member.language)
                 for member in members}
        owner = next((member for member in members if member.user_id == room.owner_id), None)
        players = [member for member in members if room.is_player(member.user_id)]
        not_ready = [member for member in players if missing[member.user_id] and member is not owner]
        messages = [member_reminder(member.user_id, room, missing[member.user_id], langs[member.user_id])
                    for member in not_ready]
        if owner is not None:
            messages.append(_owner_summary(room, owner.user_id, len(players),
                                           sum(not missing[member.user_id] for member in players),
                                           not_ready, missing[owner.user_id], langs[owner.user_id]))

    logger.info(f'The reminder for the room [{room_number}]: {len(not_ready)} players are not ready.')
    await broadcaster(messages)


def _missing_lines(items: list[str], lang: TranslationMainSchema) -> str:
    texts = lang.messages.game_menu.draw_reminder
    names = {WISH: texts.missing_wish, ADDRESS: texts.missing_address, NUMBER: texts.missing_number}
    return '\n'.join(names[item] for item in items)


def member_reminder(user_id: int, room, missing: list[str], lang: TranslationMainSchema,
                    nudge: bool = False) -> dict:
    """
    Wishes are filled in in the room, the address and the phone in the
    profile. nudge: the owner sent it, not the reminder before the draw.
    """
    texts = lang.messages.game_menu.draw_reminder
    buttons = {}
    if WISH in missing:
        buttons[lang.buttons.room_menu.subscribe.to_room] = f'room_menu_{room.number}'
    if ADDRESS in missing or NUMBER in missing:
        buttons[lang.buttons.main_menu.user_profile] = 'menu_user_profile'
    return {
        'user_id': user_id,
        'text': format_html(texts.owner_nudge if nudge else texts.member_reminder,
                            room_name=room.name, missing=_missing_lines(missing, lang)),
        'reply_markup': generate_inline_keyboard(buttons),
    }


def _owner_summary(room, owner_id: int, total: int, ready: int, not_ready: list,
                   owner_missing: list[str], lang: TranslationMainSchema) -> dict:
    """The owner is not reminded separately: the summary says what the owner lacks."""
    texts = lang.messages.game_menu.draw_reminder
    if ready == total and total >= MIN_PLAYERS:
        text = format_html(texts.owner_all_ready, room_name=room.name, total=total)
    else:
        parts = [format_html(texts.owner_summary, room_name=room.name, ready=ready, total=total)]
        if not_ready:
            unnamed = lang.formatter.name_is_not_specified
            parts.append(format_html(texts.owner_others_missing, names='\n'.join(
                f'• {get_full_name(member) or unnamed}' for member in not_ready)))
        if owner_missing:
            parts.append(format_html(texts.owner_self_missing, missing=_missing_lines(owner_missing, lang)))
        if total < MIN_PLAYERS:
            parts.append(lang.messages.game_menu.start_game.count_players)
        text = '\n\n'.join(parts)
    return {
        'user_id': owner_id,
        'text': text,
        'reply_markup': generate_inline_keyboard(
            {lang.buttons.room_menu.subscribe.to_room: f'room_menu_{room.number}'}),
    }
