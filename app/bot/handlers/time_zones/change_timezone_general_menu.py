"""
Timezone selection: letter -> country -> timezone.

State after each step (the state names are one step ahead of the screen):
the letters are shown in selecting_country, the countries of a letter in
selecting_timezone and the timezones of a country in confirmation. Every
screen has a "Back" button; buttons of any step work in any of the states,
so "Back" needs no state of its own.

Only the room number (for returning to the game menu) is kept in FSM data.
"""
import logging
import unicodedata
from functools import lru_cache

import pycountry
import pytz
from aiogram import F, Router, types
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.formatting import format_html
from app.bot.handlers.pagination import Pagination
from app.bot.keyboards.common import back_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.states.time_zones_states import TimeZoneStates
from app.core.database.repo.users import UserRepo

logger = logging.getLogger(__name__)
router = Router()

PAGE_SIZE = 5
LETTERS_IN_ROW = 5
ANY_STEP = StateFilter(TimeZoneStates)


@lru_cache
def countries_by_letter() -> dict[str, list]:
    """Countries that have timezones, by the first letter of the name
    without diacritics (Åland Islands -> A)."""
    result: dict[str, list] = {}
    for country in sorted(pycountry.countries, key=lambda c: c.name):
        if country.alpha_2 in pytz.country_timezones:
            result.setdefault(_first_letter(country.name), []).append(country)
    return dict(sorted(result.items()))


def _first_letter(name: str) -> str:
    return unicodedata.normalize('NFKD', name)[0].upper()


def _with_back(markup: InlineKeyboardMarkup, text: str, callback_data: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        *markup.inline_keyboard, [InlineKeyboardButton(text=text, callback_data=callback_data)]
    ])


async def _entry_callback(state: FSMContext) -> str:
    room_number = (await state.get_data()).get('room_number')
    return f'change_time_zone_{room_number}' if room_number else 'change_time_zone'


async def _source_callback(state: FSMContext) -> str:
    """Where the flow was started from: the game menu of a room or the profile."""
    room_number = (await state.get_data()).get('room_number')
    return f'room_start-game_{room_number}' if room_number else 'profile_edit'


def _page_callback(data: str) -> tuple[str, str, int]:
    """``next_country:S:1`` -> ('next', 'S', 1)"""
    action, key, page = data.split(':')
    return action.split('_')[0], key, int(page)


# --- letters ----------------------------------------------------------------

@router.callback_query(F.data.regexp(r'^change_time_zone(_[0-9]+)?$'))
async def get_letter(callback: types.CallbackQuery,
                     state: FSMContext,
                     lang: TranslationMainSchema,
                     room_number: int | None):
    await state.set_data({'room_number': room_number} if room_number else {})
    await callback.message.edit_text(
        text=lang.messages.time_zone_menu.letter_of_country,
        reply_markup=_with_back(_letter_keyboard(), lang.buttons.return_back_button,
                                await _source_callback(state)),
    )
    await state.set_state(TimeZoneStates.selecting_country)


def _letter_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for letter in countries_by_letter():
        builder.button(text=letter, callback_data=f'selected_letter:{letter}')
    builder.adjust(LETTERS_IN_ROW)
    return builder.as_markup()


# --- countries --------------------------------------------------------------

@router.callback_query(F.data.regexp(r'^selected_letter:[A-Z]$'), ANY_STEP)
async def process_letter_callback(callback: types.CallbackQuery,
                                  state: FSMContext,
                                  lang: TranslationMainSchema):
    await _show_countries(callback, state, lang, letter=callback.data.split(':')[1], page=1)


@router.callback_query(F.data.regexp(r'^(prev|next)_country:[A-Z]:[0-9]{1,3}$'), ANY_STEP)
async def process_country_page_callback(callback: types.CallbackQuery,
                                        state: FSMContext,
                                        lang: TranslationMainSchema):
    direction, letter, page = _page_callback(callback.data)
    await _show_countries(callback, state, lang, letter, page + (1 if direction == 'next' else -1))


async def _show_countries(callback: types.CallbackQuery,
                          state: FSMContext,
                          lang: TranslationMainSchema,
                          letter: str,
                          page: int) -> None:
    if letter not in countries_by_letter():
        logger.warning(f'No countries for the letter [{letter}] from [{callback.from_user.id}]')
        return
    await callback.message.edit_text(
        text=lang.messages.time_zone_menu.select_country,
        reply_markup=_with_back(get_country_keyboard(letter, page), lang.buttons.return_back_button,
                                await _entry_callback(state)),
    )
    await state.set_state(TimeZoneStates.selecting_timezone)


def get_country_keyboard(letter: str, page: int = 1) -> InlineKeyboardMarkup:
    return Pagination(countries_by_letter().get(letter, []), PAGE_SIZE,
                      callback_next_prefix=f'next_country:{letter}',
                      callback_back_prefix=f'prev_country:{letter}',
                      callback_prefix='selected_country',
                      keyboard_name_or_method='name',
                      callback_name_or_method='alpha_2'
                      ).inline_pagination(page)


# --- timezones --------------------------------------------------------------

@router.callback_query(F.data.regexp(r'^selected_country:[A-Z]{2}$'), ANY_STEP)
async def process_country_callback(callback: types.CallbackQuery,
                                   state: FSMContext,
                                   lang: TranslationMainSchema):
    await _show_timezones(callback, state, lang, country_code=callback.data.split(':')[1], page=1)


@router.callback_query(F.data.regexp(r'^(prev|next)_timezone:[A-Z]{2}:[0-9]{1,3}$'), ANY_STEP)
async def process_timezone_page_callback(callback: types.CallbackQuery,
                                         state: FSMContext,
                                         lang: TranslationMainSchema):
    direction, country_code, page = _page_callback(callback.data)
    await _show_timezones(callback, state, lang, country_code, page + (1 if direction == 'next' else -1))


async def _show_timezones(callback: types.CallbackQuery,
                          state: FSMContext,
                          lang: TranslationMainSchema,
                          country_code: str,
                          page: int) -> None:
    country = pycountry.countries.get(alpha_2=country_code)
    if country is None or country_code not in pytz.country_timezones:
        logger.warning(f'No timezones for the country [{country_code}] from [{callback.from_user.id}]')
        return
    await callback.message.edit_text(
        text=lang.messages.time_zone_menu.select_timezone,
        reply_markup=_with_back(get_timezone_keyboard(country_code, page), lang.buttons.return_back_button,
                                f'selected_letter:{_first_letter(country.name)}'),
    )
    await state.set_state(TimeZoneStates.confirmation)


def get_timezone_keyboard(country_code: str, page: int = 1) -> InlineKeyboardMarkup:
    return Pagination(pytz.country_timezones.get(country_code, []), PAGE_SIZE,
                      callback_next_prefix=f'next_timezone:{country_code}',
                      callback_back_prefix=f'prev_timezone:{country_code}',
                      callback_prefix='selected_timezone',
                      ).inline_pagination(page)


@router.callback_query(F.data.startswith('selected_timezone:'), ANY_STEP)
async def process_timezone_callback(callback: types.CallbackQuery,
                                    state: FSMContext,
                                    session: AsyncSession,
                                    lang: TranslationMainSchema):
    timezone = callback.data.split(':', 1)[1]
    if timezone not in pytz.all_timezones_set:
        # callback data comes from the client: never store an unknown timezone
        logger.warning(f'Unknown timezone [{timezone}] from [{callback.from_user.id}]')
        return

    await UserRepo(session).update_user(user_id=callback.from_user.id, timezone=timezone)
    source = await _source_callback(state)
    await state.clear()
    await callback.message.edit_text(
        text=format_html(lang.messages.time_zone_menu.selected_timezone, timezone=timezone),
        reply_markup=back_keyboard(lang, source),
    )
