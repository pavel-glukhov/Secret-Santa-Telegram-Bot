"""Choosing the time of the draw (owner): a day in the calendar and a range, or a typed date and time."""
import logging
from datetime import date, datetime, time, timedelta

import pytz
from aiogram import F, Router, types
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.communication.telegram_messaging import broadcaster
from app.bot.dates import read_datetime, show_date, show_datetime
from app.bot.formatting import format_html
from app.bot.filters.rooms import RoomAccess, room_action
from app.bot.handlers.rooms.rooms_general_menu import show_room_menu
from app.bot.keyboards.calendar import TIME_RANGE_CALLBACKS, generate_calendar, generate_time_ranges
from app.bot.keyboards.common import generate_inline_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.states.start_game_states import DateTimePicker
from app.bot.utils import to_user_timezone
from app.bot.views.rooms import closed_room_view
from app.core.database.repo.rooms import RoomRepo
from app.core.database.repo.users import UserRepo
from app.core.draw import MIN_PLAYERS
from app.core.scheduler.operations import TaskScheduler
from app.services.draw_time import parse_hhmm, random_draw_time
from app.services.draws import set_draw

logger = logging.getLogger(__name__)

router = Router()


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
            time_to_send = show_datetime(to_user_timezone(task.next_run_time, user.timezone))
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
        logger.warning(f'Unexpected callback data {callback.data!r} from [{callback.from_user.id}]')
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
        logger.warning(f'Unexpected callback data {callback.data!r} from [{callback.from_user.id}]')
        return
    now = (await _user_now(session, callback.from_user.id)).replace(tzinfo=None)
    if selected_day < now.date():
        return

    await state.update_data(selected_date=selected_day.isoformat())
    await callback.message.edit_text(
        text=format_html(lang.messages.game_menu.start_game.choose_time,
                         date=show_date(selected_day)),
        reply_markup=generate_time_ranges(selected_day, now, lang)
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
        start_time, end_time = parse_hhmm(start), parse_hhmm(end)
    except (KeyError, ValueError):
        logger.warning(f'Unexpected callback data {callback.data!r} from [{callback.from_user.id}]')
        return

    now = (await _user_now(session, callback.from_user.id)).replace(tzinfo=None)
    draw_at = random_draw_time(selected_day, start_time, end_time, now)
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
        typed = read_datetime(message.text)
    except ValueError:
        tomorrow_evening = datetime.combine(
            (await _user_now(session, message.from_user.id)).date() + timedelta(days=1),
            time(18, 0)
        )
        await message.answer(text=format_html(
            lang.messages.game_menu.start_game.invalid_datetime,
            example=show_datetime(tomorrow_evening)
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
            current_time_str=show_datetime(current_time),
            datetime_obj_str=show_datetime(draw_at),
        )
        return message_text, keyboard_inline, []

    # timezone-aware when the user has a timezone, otherwise server local time
    reset_gift_day, notices = await set_draw(session, room, draw_at, draw_at_local.date(), user_id)
    await state.clear()

    keyboard_inline = generate_inline_keyboard(
        {lang.buttons.return_back_button: f"room_menu_{room_number}"}
    )
    message_text = format_html(lang.messages.game_menu.start_game.time_set_to,
        datetime_set_to=show_datetime(draw_at_local)
    )
    if reset_gift_day:
        message_text += '\n\n' + format_html(lang.messages.rooms_menu.exchange_date.reset_by_draw,
                                             date=show_date(reset_gift_day))
    return message_text, keyboard_inline, notices


async def _user_timezone(session: AsyncSession, user_id: int):
    user = await UserRepo(session).get_user_or_none(user_id)
    return pytz.timezone(user.timezone) if user and user.timezone else None


async def _user_now(session: AsyncSession, user_id: int) -> datetime:
    """Current time in the user's timezone (server time if it is not set)."""
    timezone = await _user_timezone(session, user_id)
    return datetime.now(timezone) if timezone else datetime.now()
