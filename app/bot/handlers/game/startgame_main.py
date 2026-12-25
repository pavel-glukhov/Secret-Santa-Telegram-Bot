import logging
import random
from calendar import monthrange
from datetime import date, datetime, time, timedelta, timezone

import pytz
from aiogram import F, Router, types
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from dateutil.relativedelta import relativedelta
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.communication.draw_reminder import schedule_draw_reminder
from app.bot.communication.exchange_reminder import remove_exchange_reminder
from app.bot.communication.telegram_messaging import broadcaster
from app.bot.formatting import format_html
from app.bot.filters.rooms import RoomAccess, room_action
from app.bot.communication.result_mailing import MIN_PLAYERS, send_result_of_game
from app.bot.handlers.formatters import EXCHANGE_DATE_FORMAT, exchange_date_line
from app.bot.handlers.rooms.rooms_general_menu import closed_room_view, show_room_menu
from app.bot.keyboards.common import generate_inline_keyboard
from app.bot.languages.loader import language_return_dataclass
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.states.start_game_states import DateTimePicker
from app.bot.utils import to_user_timezone
from app.core.database.models import Room
from app.core.database.repo.rooms import RoomRepo
from app.core.database.repo.users import UserRepo
from app.core.redis import get_redis_client
from app.core.scheduler.operations import TaskScheduler

logger = logging.getLogger(__name__)

router = Router()

# Time ranges offered after a day is chosen; the draw time is random inside the range.
TIME_RANGES = (
    ("00:00", "06:00"),
    ("06:00", "09:00"),
    ("09:00", "12:00"),
    ("12:00", "15:00"),
    ("15:00", "18:00"),
    ("18:00", "21:00"),
    ("21:00", "00:00"),
)
TIME_RANGE_CALLBACKS = {f"cal_time_{start.replace(':', '')}_{end.replace(':', '')}" for start, end in TIME_RANGES}
TYPED_DATETIME_FORMAT = "%Y-%m-%d %H:%M"
# the draw time as the owner sees it: in the game menu and when it is set
DRAW_TIME_FORMAT = "%b-%d-%Y %H:%M"
# members are told only the day: the time inside the range stays a surprise
NOTICE_DATE_FORMAT = "%d.%m.%Y"


@router.callback_query(room_action('start-game'), RoomAccess('owner'))
async def start_game(callback: types.CallbackQuery,
                     state: FSMContext,
                     session: AsyncSession,
                     lang: TranslationMainSchema,
                     room_number: int):
    await state.clear()
    room = await RoomRepo(session).get(room_number)
    if room.is_closed:
        await show_room_menu(callback, session, lang, room_number)
        return

    task = TaskScheduler().get_task(task_id=room_number)
    user = await UserRepo(session).get_user_or_none(callback.from_user.id)
    timezone = user.timezone or lang.messages.game_menu.start_game.time_zone_inf

    change_datetime_button = lang.buttons.game_menu.room_change_game_dt
    change_timezone_button = lang.buttons.game_menu.change_time_zone
    return_back_button = lang.buttons.return_back_button

    keyboard = {
        change_datetime_button: f"room_change-game-dt_{room_number}",
        change_timezone_button: f"change_time_zone_{room_number}",
        return_back_button: f"room_menu_{room_number}"
    }

    if len(room.players) < MIN_PLAYERS:
        message_text = lang.messages.game_menu.start_game.count_players
        keyboard.pop(lang.buttons.game_menu.change_time_zone)
    else:
        if task:
            time_to_send = to_user_timezone(
                task.next_run_time, user.timezone
            ).strftime(DRAW_TIME_FORMAT)
            message_text = format_html(lang.messages.game_menu.start_game.msg_to_send,
                time_to_send=time_to_send
            )
        else:
            message_text = format_html(lang.messages.game_menu.start_game.time_not_set,
                timezone=timezone
            )

    keyboard_inline = generate_inline_keyboard(keyboard)
    await callback.message.edit_text(
        text=message_text,
        reply_markup=keyboard_inline,
    )


@router.callback_query(room_action('change-game-dt'), RoomAccess('owner'))
async def start_datetime(callback: types.CallbackQuery,
                         state: FSMContext,
                         session: AsyncSession,
                         lang: TranslationMainSchema,
                         room_number: int):
    if (await RoomRepo(session).get(room_number)).is_closed:
        await state.clear()
        await show_room_menu(callback, session, lang, room_number)
        return

    await state.set_data({'room_number': room_number})
    await state.set_state(DateTimePicker.picking_datetime)
    today = (await _user_now(session, callback.from_user.id)).date()
    await callback.message.edit_text(
        text=lang.messages.game_menu.start_game.choose_date,
        reply_markup=generate_calendar(today.year, today.month, today, lang)
    )


@router.callback_query(DateTimePicker.picking_datetime, F.data.regexp(r'^cal_month_[0-9]{4}_[0-9]{1,2}$'),
                       RoomAccess('owner', room_from_state=True))
async def calendar_change_month(callback: CallbackQuery,
                                session: AsyncSession,
                                lang: TranslationMainSchema):
    try:
        _, _, year, month = callback.data.split("_")
        month_start = date(int(year), int(month), 1)
    except ValueError:
        return
    today = (await _user_now(session, callback.from_user.id)).date()
    if month_start < today.replace(day=1):
        return
    await callback.message.edit_text(
        text=lang.messages.game_menu.start_game.choose_date,
        reply_markup=generate_calendar(month_start.year, month_start.month, today, lang)
    )


@router.callback_query(DateTimePicker.picking_datetime, F.data.regexp(r'^cal_day_[0-9]{4}-[0-9]{2}-[0-9]{2}$'),
                       RoomAccess('owner', room_from_state=True))
async def calendar_day_selected(callback: CallbackQuery,
                                state: FSMContext,
                                session: AsyncSession,
                                lang: TranslationMainSchema):
    try:
        selected_day = date.fromisoformat(callback.data.removeprefix('cal_day_'))
    except ValueError:
        return
    now = (await _user_now(session, callback.from_user.id)).replace(tzinfo=None)
    if selected_day < now.date():
        return

    await state.update_data(selected_date=selected_day.isoformat())
    await callback.message.edit_text(
        text=format_html(lang.messages.game_menu.start_game.choose_time,
                         date=selected_day.strftime("%d.%m.%Y")),
        reply_markup=_generate_time_ranges_keyboard(selected_day, now, lang)
    )


@router.callback_query(DateTimePicker.picking_datetime, F.data.in_(TIME_RANGE_CALLBACKS),
                       RoomAccess('owner', room_from_state=True))
async def calendar_time_selected(callback: CallbackQuery,
                                 state: FSMContext,
                                 session: AsyncSession,
                                 lang: TranslationMainSchema):
    state_data = await state.get_data()
    try:
        _, _, start, end = callback.data.split("_")
        selected_day = date.fromisoformat(state_data['selected_date'])
        start_time, end_time = _parse_hhmm(start), _parse_hhmm(end)
    except (KeyError, ValueError):
        return

    now = (await _user_now(session, callback.from_user.id)).replace(tzinfo=None)
    draw_at = _random_draw_time(selected_day, start_time, end_time, now)
    text, keyboard, notices = await _apply_draw_time(
        session, state, lang,
        room_number=state_data['room_number'],
        user_id=callback.from_user.id,
        draw_at_local=draw_at or datetime.combine(selected_day, start_time),
    )
    await callback.message.edit_text(text=text, reply_markup=keyboard)
    if notices:
        await broadcaster(notices)


@router.message(DateTimePicker.picking_datetime, F.text, RoomAccess('owner'))
async def datetime_typed(message: Message,
                         state: FSMContext,
                         session: AsyncSession,
                         lang: TranslationMainSchema):
    try:
        typed = datetime.fromisoformat(message.text.strip())
    except ValueError:
        tomorrow_evening = datetime.combine(
            (await _user_now(session, message.from_user.id)).date() + timedelta(days=1),
            time(18, 0)
        )
        await message.answer(text=format_html(
            lang.messages.game_menu.start_game.invalid_datetime,
            example=tomorrow_evening.strftime(TYPED_DATETIME_FORMAT)
        ))
        return

    state_data = await state.get_data()
    text, keyboard, notices = await _apply_draw_time(
        session, state, lang,
        room_number=state_data['room_number'],
        user_id=message.from_user.id,
        draw_at_local=typed.replace(tzinfo=None, second=0, microsecond=0),
    )
    await message.answer(text=text, reply_markup=keyboard)
    if notices:
        await broadcaster(notices)


async def _apply_draw_time(session: AsyncSession,
                           state: FSMContext,
                           lang: TranslationMainSchema,
                           room_number: int,
                           user_id: int,
                           draw_at_local: datetime) -> tuple[str, InlineKeyboardMarkup, list[dict]]:
    """
    Schedule the draw at draw_at_local (wall time of the user's timezone,
    server time if the user has none). Returns the answer for the user and
    the notices for the other members, to send after the answer.

    A room closed meanwhile (the draw took place, or it was closed for lack
    of players) is not reopened here: a second draw would add its results
    to those of the first one. A room closed for lack of players is
    reopened with "Activate room" first.
    """
    room = await RoomRepo(session).get(room_number)
    if room.is_closed:
        await state.clear()
        return *await closed_room_view(room, user_id, session, lang), []

    timezone = await _user_timezone(session, user_id)
    draw_at = timezone.localize(draw_at_local) if timezone else draw_at_local
    current_time = datetime.now(timezone) if timezone else datetime.now()

    if draw_at <= current_time:
        keyboard_inline = generate_inline_keyboard(
            {lang.buttons.game_menu.room_change_game_dt: f"room_change-game-dt_{room_number}",
             lang.buttons.cancel_button: 'cancel'}
        )
        message_text = format_html(lang.messages.game_menu.start_game.expired_datetime,
            current_time_str=current_time.strftime("%Y.%m.%d %H:%M"),
            datetime_obj_str=draw_at.strftime("%Y.%m.%d %H:%M"),
        )
        return message_text, keyboard_inline, []

    # timezone-aware when the user has a timezone, otherwise server local time
    reset_gift_day, notices = await set_draw(session, room, draw_at, draw_at_local.date(), user_id)
    await state.clear()

    keyboard_inline = generate_inline_keyboard(
        {lang.buttons.return_back_button: f"room_menu_{room_number}"}
    )
    message_text = format_html(lang.messages.game_menu.start_game.time_set_to,
        datetime_set_to=draw_at_local.strftime(DRAW_TIME_FORMAT)
    )
    if reset_gift_day:
        message_text += '\n\n' + format_html(lang.messages.rooms_menu.exchange_date.reset_by_draw,
                                             date=reset_gift_day.strftime(EXCHANGE_DATE_FORMAT))
    return message_text, keyboard_inline, notices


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

    reset_gift_day = None
    if room.exchange_date and room.exchange_date < draw_day:
        # the gifts cannot be given before the draw
        reset_gift_day = room.exchange_date
        await RoomRepo(session).update(room.number, exchange_date=None)
        remove_exchange_reminder(room.number)
    return reset_gift_day, await _draw_notices(session, room, owner_id, job.next_run_time, previous_draw_at)


async def _draw_notices(session: AsyncSession,
                        room,
                        owner_id: int | None,
                        draw_at: datetime,
                        previous_draw_at: datetime | None) -> list[dict]:
    """
    The draw day for every member but the owner, in the member's language
    and timezone. A member whose day did not change is not told again.
    """
    redis_client = get_redis_client()
    notices = []
    for member in await RoomRepo(session).get_list_members(room.number):
        if member.user_id == owner_id:
            continue
        day = to_user_timezone(draw_at, member.timezone).date()
        if previous_draw_at and to_user_timezone(previous_draw_at, member.timezone).date() == day:
            continue
        member_lang = await language_return_dataclass(redis_client, member.language)
        texts = member_lang.messages.game_menu.start_game
        if previous_draw_at:
            template = texts.draw_rescheduled_notice
        elif room.gifts_are_sent:
            template = texts.draw_scheduled_notice
        else:
            template = texts.draw_scheduled_notice_in_person
        text = format_html(template, room_name=room.name, date=day.strftime(NOTICE_DATE_FORMAT))
        if exchange := exchange_date_line(room, member_lang):
            text += f'\n\n{exchange}'
        notices.append({
            'user_id': member.user_id,
            'text': text,
            'reply_markup': generate_inline_keyboard(
                {member_lang.buttons.room_menu.subscribe.to_room: f'room_menu_{room.number}'}),
        })
    return notices


async def _user_timezone(session: AsyncSession, user_id: int):
    user = await UserRepo(session).get_user_or_none(user_id)
    return pytz.timezone(user.timezone) if user and user.timezone else None


async def _user_now(session: AsyncSession, user_id: int) -> datetime:
    """Current time in the user's timezone (server time if it is not set)."""
    timezone = await _user_timezone(session, user_id)
    return datetime.now(timezone) if timezone else datetime.now()


def _parse_hhmm(value: str) -> time:
    if len(value) != 4 or not value.isdigit():
        raise ValueError(f"Invalid time: {value!r}")
    return time(int(value[:2]), int(value[2:]))


def _range_bounds(day: date, start: time, end: time) -> tuple[datetime, datetime]:
    """A range ending at or before its start (21:00-00:00) ends on the next day."""
    start_dt = datetime.combine(day, start)
    end_dt = datetime.combine(day, end)
    if end_dt <= start_dt:
        end_dt += timedelta(days=1)
    return start_dt, end_dt


def _random_draw_time(day: date, start: time, end: time, now: datetime) -> datetime | None:
    """
    Random minute of the range on the given day that is still in the future
    (now is naive wall time), None if the range is already over.
    """
    start_dt, end_dt = _range_bounds(day, start, end)
    earliest = max(start_dt, now.replace(second=0, microsecond=0) + timedelta(minutes=1))
    if earliest >= end_dt:
        return None
    picked = datetime.combine(
        earliest.date(), time.fromisoformat(_get_random_time(f"{earliest:%H:%M}", f"{end_dt:%H:%M}")))
    # the range may cross midnight (21:00-00:00 picked at 23:30)
    return picked if picked >= earliest else picked + timedelta(days=1)


def generate_calendar(year: int,
                      month: int,
                      today: date,
                      lang: TranslationMainSchema,
                      footer: list[InlineKeyboardButton] | None = None) -> InlineKeyboardMarkup:
    """Month calendar; days before today cannot be chosen. footer: the buttons under it, Cancel by default."""
    builder = InlineKeyboardBuilder()
    month_start = date(year, month, 1)
    prev_month = month_start - relativedelta(months=1)
    next_month = month_start + relativedelta(months=1)

    can_go_back = month_start > today.replace(day=1)
    builder.row(
        InlineKeyboardButton(
            text="⬅️" if can_go_back else " ",
            callback_data=f"cal_month_{prev_month.year}_{prev_month.month}" if can_go_back else "ignore"
        ),
        InlineKeyboardButton(text=f"{month:02d}.{year}", callback_data="ignore"),
        InlineKeyboardButton(text="➡️", callback_data=f"cal_month_{next_month.year}_{next_month.month}")
    )
    builder.row(
        *[InlineKeyboardButton(text=d, callback_data="ignore")
          for d in lang.messages.game_menu.start_game.days_short]
    )

    # days_short starts with Monday, as date.weekday() does
    row = [InlineKeyboardButton(text=" ", callback_data="ignore")
           for _ in range(month_start.weekday())]
    for day in range(1, monthrange(year, month)[1] + 1):
        current = date(year, month, day)
        if current < today:
            row.append(InlineKeyboardButton(text="·", callback_data="ignore"))
        else:
            row.append(InlineKeyboardButton(text=str(day), callback_data=f"cal_day_{current.isoformat()}"))
        if len(row) == 7:
            builder.row(*row)
            row = []
    if row:
        row += [InlineKeyboardButton(text=" ", callback_data="ignore") for _ in range(7 - len(row))]
        builder.row(*row)

    for button in footer or [InlineKeyboardButton(text=lang.buttons.cancel_button, callback_data="cancel")]:
        builder.row(button)
    return builder.as_markup()


def _generate_time_ranges_keyboard(day: date,
                                   now: datetime,
                                   lang: TranslationMainSchema) -> InlineKeyboardMarkup:
    """Ranges of the chosen day that are not over yet (now is naive wall time)."""
    builder = InlineKeyboardBuilder()
    for start, end in TIME_RANGES:
        start_time, end_time = time.fromisoformat(start), time.fromisoformat(end)
        if _random_draw_time(day, start_time, end_time, now) is None:
            continue
        label = lang.messages.game_menu.start_game.between.format(start=start, end=end)
        builder.button(text=label,
                       callback_data=f"cal_time_{start.replace(':', '')}_{end.replace(':', '')}")
    builder.button(text=lang.buttons.cancel_button, callback_data="cancel")
    builder.adjust(1)
    return builder.as_markup()


def _get_random_time(start_str: str, end_str: str) -> str:
    """Random "HH:MM" in [start_str, end_str); an end at or before the start is on the next day."""
    start_hour, start_minute = map(int, start_str.split(":"))
    end_hour, end_minute = map(int, end_str.split(":"))

    start_total_minutes = start_hour * 60 + start_minute
    end_total_minutes = end_hour * 60 + end_minute
    if end_total_minutes <= start_total_minutes:
        end_total_minutes += 24 * 60

    random_minutes = random.randint(start_total_minutes, end_total_minutes - 1)
    random_hour = (random_minutes // 60) % 24
    random_minute = random_minutes % 60

    return f"{random_hour:02d}:{random_minute:02d}"
