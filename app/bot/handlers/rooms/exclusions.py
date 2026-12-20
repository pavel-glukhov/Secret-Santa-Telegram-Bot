"""
Exclusions: the owner picks two members who must not draw each other
(couples, people who exchange gifts anyway). A pair works both ways.
"""
import logging
import re

from aiogram import F, Router, types
from aiogram.types import InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.communication.result_mailing import MIN_PLAYERS
from app.bot.filters.rooms import RoomAccess, room_action
from app.bot.formatting import format_html
from app.bot.handlers.formatters import get_full_name
from app.bot.handlers.rooms.members import member_keyboard
from app.bot.handlers.rooms.rooms_general_menu import show_room_menu
from app.bot.keyboards.common import back_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.core.database.models import Room, User
from app.core.database.repo.exclusions import ExclusionRepo, ordered
from app.core.database.repo.rooms import RoomRepo
from app.core.draw import random_cycle

logger = logging.getLogger(__name__)
router = Router()

# room_excl-add_<room>, room_excl-add-p<page>_<room>: choose the first member
ADD = re.compile(r'^room_excl-add(?:-p([0-9]+))?_[0-9]+$')
# room_excl-a-<first>_<room>, room_excl-a-<first>-p<page>_<room>: choose the second one
FIRST = re.compile(r'^room_excl-a-([0-9]+)(?:-p([0-9]+))?_[0-9]+$')
# room_excl-b-<first>-<second>_<room> adds the pair, room_excl-del-... removes it
PAIR = re.compile(r'^room_excl-(b|del)-([0-9]+)-([0-9]+)_[0-9]+$')


@router.callback_query(room_action('exclusions'), RoomAccess('owner'))
async def exclusions_menu(callback: types.CallbackQuery,
                          session: AsyncSession,
                          lang: TranslationMainSchema,
                          room_number: int):
    room = await RoomRepo(session).get(room_number)
    if room.is_closed:
        return await show_room_menu(callback, session, lang, room_number)
    await _show_exclusions(callback, session, room, lang)


@router.callback_query(F.data.regexp(ADD.pattern), RoomAccess('owner'))
async def choose_first(callback: types.CallbackQuery,
                       session: AsyncSession,
                       lang: TranslationMainSchema,
                       room_number: int):
    room = await RoomRepo(session).get(room_number)
    if room.is_closed:
        return await show_room_menu(callback, session, lang, room_number)

    texts = lang.messages.rooms_menu.members
    back = f'room_exclusions_{room_number}'
    if len(room.members) < 2:
        return await callback.message.edit_text(text=texts.exclusions_nobody, reply_markup=back_keyboard(lang, back))

    page = int(ADD.match(callback.data).group(1) or 1)
    await callback.message.edit_text(
        text=texts.exclusions_choose_first,
        reply_markup=member_keyboard(
            list(room.members), lang, page,
            label=lambda name: name,
            member_data=lambda member: f'room_excl-a-{member.user_id}_{room_number}',
            page_data=lambda target: f'room_excl-add-p{target}_{room_number}',
            back_data=back))


@router.callback_query(F.data.regexp(FIRST.pattern), RoomAccess('owner'))
async def choose_second(callback: types.CallbackQuery,
                        session: AsyncSession,
                        lang: TranslationMainSchema,
                        room_number: int):
    room = await RoomRepo(session).get(room_number)
    if room.is_closed:
        return await show_room_menu(callback, session, lang, room_number)

    first_id, page = FIRST.match(callback.data).groups()
    first = _member(room, int(first_id))
    if first is None:
        return await _show_exclusions(callback, session, room, lang)

    excluded = set(await ExclusionRepo(session).pairs(room_number))
    candidates = [member for member in room.members
                  if member.user_id != first.user_id
                  and ordered(first.user_id, member.user_id) not in excluded]
    if not candidates:
        return await _show_exclusions(callback, session, room, lang)

    await callback.message.edit_text(
        text=format_html(lang.messages.rooms_menu.members.exclusions_choose_second,
                         name=get_full_name(first) or lang.formatter.name_is_not_specified),
        reply_markup=member_keyboard(
            candidates, lang, int(page or 1),
            label=lambda name: name,
            member_data=lambda member: f'room_excl-b-{first.user_id}-{member.user_id}_{room_number}',
            page_data=lambda target: f'room_excl-a-{first.user_id}-p{target}_{room_number}',
            back_data=f'room_excl-add_{room_number}'))


@router.callback_query(F.data.regexp(PAIR.pattern), RoomAccess('owner'))
async def change_pair(callback: types.CallbackQuery,
                      session: AsyncSession,
                      lang: TranslationMainSchema,
                      room_number: int):
    room = await RoomRepo(session).get(room_number)
    if room.is_closed:
        return await show_room_menu(callback, session, lang, room_number)

    action, first_id, second_id = PAIR.match(callback.data).groups()
    first_id, second_id = int(first_id), int(second_id)
    repo = ExclusionRepo(session)
    if action == 'del':
        if await repo.remove(room_number, first_id, second_id):
            logger.info(f'An exclusion of the room [{room_number}] was removed')
        return await _show_exclusions(callback, session, room, lang)

    if first_id == second_id or _member(room, first_id) is None or _member(room, second_id) is None:
        return await _show_exclusions(callback, session, room, lang)

    pairs = await repo.pairs(room_number) + [ordered(first_id, second_id)]
    if not draw_possible(room, pairs):
        return await callback.message.edit_text(
            text=lang.messages.rooms_menu.members.exclusion_impossible,
            reply_markup=back_keyboard(lang, f'room_exclusions_{room_number}'))

    if await repo.add(room_number, first_id, second_id):
        logger.info(f'An exclusion was added to the room [{room_number}]')
    await _show_exclusions(callback, session, room, lang)


def draw_possible(room: Room, pairs: list[tuple[int, int]]) -> bool:
    """A room with fewer players than a draw needs is not checked yet: more may join."""
    ids = [member.user_id for member in room.members]
    if len(ids) < MIN_PLAYERS:
        return True
    return random_cycle(ids, {frozenset(pair) for pair in pairs}) is not None


def _member(room: Room, user_id: int) -> User | None:
    return next((member for member in room.members if member.user_id == user_id), None)


async def _show_exclusions(callback: types.CallbackQuery, session: AsyncSession, room: Room,
                           lang: TranslationMainSchema) -> None:
    texts = lang.messages.rooms_menu.members
    buttons = lang.buttons.room_menu.user_room_buttons
    unnamed = lang.formatter.name_is_not_specified
    names = {member.user_id: get_full_name(member) or unnamed for member in room.members}
    pairs = await ExclusionRepo(session).pairs(room.number)

    # a builder, not a dict: two pairs may have the same names
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text=buttons.exclusion_add, callback_data=f'room_excl-add_{room.number}'))
    lines = []
    for first_id, second_id in pairs:
        pair = f'{names[first_id]} ↔ {names[second_id]}'
        lines.append(f'• {pair}')
        builder.row(InlineKeyboardButton(text=f'❌ {pair}',
                                         callback_data=f'room_excl-del-{first_id}-{second_id}_{room.number}'))
    builder.row(InlineKeyboardButton(text=lang.buttons.return_back_button,
                                     callback_data=f'room_member-list_{room.number}'))

    await callback.message.edit_text(
        text=format_html(texts.exclusions_menu, room_name=room.name,
                         pairs='\n'.join(lines) or texts.exclusions_none),
        reply_markup=builder.as_markup())
