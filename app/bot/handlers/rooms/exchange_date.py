"""The gift day of a room (owner): chosen in a calendar, not before the draw day."""
import logging
from datetime import date, datetime

import pytz
from aiogram import F, Router, types
from aiogram.fsm.context import FSMContext
from aiogram.types import InlineKeyboardButton
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.communication.exchange_reminder import remove_exchange_reminder, schedule_exchange_reminder
from app.bot.dates import show_date
from app.bot.filters.rooms import RoomAccess, room_action
from app.bot.formatting import format_html
from app.bot.keyboards.calendar import generate_calendar
from app.bot.keyboards.common import back_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.states.rooms_states import ExchangeDatePicker
from app.bot.utils import to_user_timezone
from app.core.database.repo.game_result import GameResultRepo
from app.core.database.repo.rooms import RoomRepo
from app.core.database.repo.users import UserRepo
from app.core.scheduler.operations import TaskScheduler

logger = logging.getLogger(__name__)
router = Router()


@router.callback_query(room_action('exchange-date'), RoomAccess('owner'))
async def exchange_date_menu(callback: types.CallbackQuery,
                             state: FSMContext,
                             session: AsyncSession,
                             lang: TranslationMainSchema,
                             room_number: int):
    if await _draw_held(session, room_number):
        await state.clear()
        return await _show_locked(callback, lang, room_number)

    room = await RoomRepo(session).get(room_number)
    first_day = await _first_day(session, callback.from_user.id, room_number)
    shown = room.exchange_date if room.exchange_date and room.exchange_date >= first_day else first_day
    await state.set_data({'room_number': room_number})
    await state.set_state(ExchangeDatePicker.picking_date)
    await callback.message.edit_text(
        text=_menu_text(room, lang),
        reply_markup=generate_calendar(shown.year, shown.month, first_day, lang,
                                       _footer(room, lang)),
    )


@router.callback_query(ExchangeDatePicker.picking_date, F.data.regexp(r'^cal_month_[0-9]{4}_[0-9]{1,2}$'),
                       RoomAccess('owner', room_from_state=True))
async def exchange_change_month(callback: types.CallbackQuery,
                                state: FSMContext,
                                session: AsyncSession,
                                lang: TranslationMainSchema):
    room_number = (await state.get_data())['room_number']
    try:
        _, _, year, month = callback.data.split('_')
        month_start = date(int(year), int(month), 1)
    except ValueError:
        logger.warning(f'Unexpected callback data {callback.data!r} from [{callback.from_user.id}]')
        return
    first_day = await _first_day(session, callback.from_user.id, room_number)
    if month_start < first_day.replace(day=1):
        return
    room = await RoomRepo(session).get(room_number)
    await callback.message.edit_text(
        text=_menu_text(room, lang),
        reply_markup=generate_calendar(month_start.year, month_start.month, first_day, lang,
                                       _footer(room, lang)),
    )


@router.callback_query(ExchangeDatePicker.picking_date, F.data.regexp(r'^cal_day_[0-9]{4}-[0-9]{2}-[0-9]{2}$'),
                       RoomAccess('owner', room_from_state=True))
async def exchange_day_selected(callback: types.CallbackQuery,
                                state: FSMContext,
                                session: AsyncSession,
                                lang: TranslationMainSchema):
    room_number = (await state.get_data())['room_number']
    try:
        selected_day = date.fromisoformat(callback.data.removeprefix('cal_day_'))
    except ValueError:
        logger.warning(f'Unexpected callback data {callback.data!r} from [{callback.from_user.id}]')
        return
    if await _draw_held(session, room_number):
        await state.clear()
        return await _show_locked(callback, lang, room_number)
    if selected_day < await _first_day(session, callback.from_user.id, room_number):
        return

    await RoomRepo(session).update(room_number, exchange_date=selected_day)
    owner = await UserRepo(session).get_user_or_none(callback.from_user.id)
    schedule_exchange_reminder(room_number, selected_day, owner.timezone if owner else None)
    await state.clear()
    logger.info(f'The gift day of the room [{room_number}] is {selected_day}')
    await callback.message.edit_text(
        text=format_html(lang.messages.rooms_menu.exchange_date.changed,
                         date=show_date(selected_day)),
        reply_markup=back_keyboard(lang, f'room_config_{room_number}'),
    )


@router.callback_query(room_action('exchange-date-remove'), RoomAccess('owner'))
async def exchange_date_remove(callback: types.CallbackQuery,
                               state: FSMContext,
                               session: AsyncSession,
                               lang: TranslationMainSchema,
                               room_number: int):
    await state.clear()
    if await _draw_held(session, room_number):
        return await _show_locked(callback, lang, room_number)

    await RoomRepo(session).update(room_number, exchange_date=None)
    remove_exchange_reminder(room_number)
    await callback.message.edit_text(text=lang.messages.rooms_menu.exchange_date.removed,
                                     reply_markup=back_keyboard(lang, f'room_config_{room_number}'))


def _menu_text(room, lang: TranslationMainSchema) -> str:
    texts = lang.messages.rooms_menu.exchange_date
    current = show_date(room.exchange_date) if room.exchange_date else texts.not_set
    return format_html(texts.menu, current=current)


def _footer(room, lang: TranslationMainSchema) -> list[InlineKeyboardButton]:
    buttons = []
    if room.exchange_date:
        buttons.append(InlineKeyboardButton(text=lang.buttons.room_menu.config_menu.room_exchange_date_remove,
                                            callback_data=f'room_exchange-date-remove_{room.number}'))
    buttons.append(InlineKeyboardButton(text=lang.buttons.return_back_button,
                                        callback_data=f'room_config_{room.number}'))
    return buttons


async def _first_day(session: AsyncSession, user_id: int, room_number: int) -> date:
    """Today of the owner, or the draw day when the draw is scheduled."""
    user = await UserRepo(session).get_user_or_none(user_id)
    timezone_name = user.timezone if user else None
    first_day = (datetime.now(pytz.timezone(timezone_name)) if timezone_name else datetime.now()).date()
    if draw := TaskScheduler().get_task(room_number):
        first_day = max(first_day, to_user_timezone(draw.next_run_time, timezone_name).date())
    return first_day


async def _draw_held(session: AsyncSession, room_number: int) -> bool:
    return await GameResultRepo(session).has_draw(room_number)


async def _show_locked(callback: types.CallbackQuery, lang: TranslationMainSchema, room_number: int) -> None:
    await callback.message.edit_text(text=lang.messages.rooms_menu.exchange_date.locked,
                                     reply_markup=back_keyboard(lang, f'room_menu_{room_number}'))
