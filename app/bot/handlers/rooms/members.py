"""The members of a room as the owner sees them: readiness, reminders and removal."""
import logging
import math
import re
from collections.abc import Callable

from aiogram import F, Router, types
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.communication.draw_reminder import member_reminder
from app.bot.communication.group_cards import refresh_cards
from app.bot.communication.telegram_messaging import safe_send_message, send_many
from app.bot.filters.rooms import RoomAccess, room_action
from app.bot.formatting import SafeHtml, escape, format_html
from app.bot.handlers.formatters import get_full_name
from app.bot.handlers.pagination import INERT_CALLBACK
from app.bot.handlers.rooms.rooms_general_menu import show_room_menu
from app.bot.keyboards.common import back_keyboard, generate_inline_keyboard
from app.bot.languages.loader import language_return_dataclass
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.readiness import missing_details
from app.core.database.models import Room, User
from app.core.database.repo.rooms import RoomRepo
from app.core.database.repo.wishes import WishRepo
from app.core.redis import get_redis_client

logger = logging.getLogger(__name__)

router = Router()

READY, NOT_READY, OWNER_MARK = '✅', '⚠️', '👑'
MEMBER_PAGE_SIZE = 10
# room_remove-member_<room> or room_remove-member-p<page>_<room>
REMOVE_LIST = re.compile(r'^room_remove-member(?:-p([0-9]+))?_[0-9]+$')
# room_kick-<user>_<room> asks, room_kick-yes-<user>_<room> removes
KICK = re.compile(r'^room_kick-(yes-)?([0-9]+)_[0-9]+$')
# the owner may remind the players who are not ready once in this many seconds
NUDGE_COOLDOWN = 6 * 3600
NUDGE_KEY = 'santa:nudge:{room}'


@router.callback_query(room_action('member-list'), RoomAccess('owner'))
async def members_list(callback: types.CallbackQuery,
                       session: AsyncSession,
                       lang: TranslationMainSchema,
                       room_number: int):
    room = await RoomRepo(session).get(room_number)
    wishes = await WishRepo(session).get_room_wishes(room_number)
    marks = {member.user_id: NOT_READY if missing_details(member, wishes.get(member.user_id), room.gifts_are_sent)
             else READY for member in room.players}

    texts = lang.messages.rooms_menu.members
    message_text = format_html(texts.menu_msg,
                               room_name=room.name,
                               room_number=room_number,
                               member_string=_generate_user_name_list(
                                   room.players, lang.formatter.name_is_not_specified, marks, room.owner_id)
                               if room.players else texts.no_players)
    # an owner who only organizes is not among the numbered players
    playing = {member.user_id for member in room.players}
    for member in room.members:
        if member.user_id not in playing:
            message_text += format_html(texts.organizer,
                                        name=_member_name(member, lang.formatter.name_is_not_specified))
    if room.players:
        message_text += texts.legend_mail if room.gifts_are_sent else texts.legend_in_person

    buttons = lang.buttons.room_menu.user_room_buttons
    keyboard = {}
    if not room.is_closed and any(mark == NOT_READY for user_id, mark in marks.items() if user_id != room.owner_id):
        keyboard[buttons.nudge] = f'room_nudge_{room_number}'
    if not room.is_closed and len(room.players) >= 2:
        keyboard[buttons.exclusions] = f'room_exclusions_{room_number}'
    if _can_remove_members(room):
        keyboard[buttons.remove_member] = f'room_remove-member_{room_number}'
    keyboard[lang.buttons.return_back_button] = f'room_menu_{room_number}'
    await callback.message.edit_text(text=message_text, reply_markup=generate_inline_keyboard(keyboard))


@router.callback_query(room_action('nudge'), RoomAccess('owner'))
async def nudge_not_ready(callback: types.CallbackQuery,
                          session: AsyncSession,
                          lang: TranslationMainSchema,
                          room_number: int):
    """Remind each player who is not ready what the Santa still lacks."""
    room = await RoomRepo(session).get(room_number)
    if room.is_closed:
        return await show_room_menu(callback, session, lang, room_number)

    wishes = await WishRepo(session).get_room_wishes(room_number)
    missing = {member.user_id: missing_details(member, wishes.get(member.user_id), room.gifts_are_sent)
               for member in room.members}
    targets = [member for member in room.members if missing[member.user_id] and member.user_id != room.owner_id]
    if not targets:
        return await members_list(callback, session, lang, room_number)

    texts = lang.messages.rooms_menu.members
    back = back_keyboard(lang, f'room_member-list_{room_number}')
    redis_client = get_redis_client()
    key = NUDGE_KEY.format(room=room_number)
    if not redis_client.set(key, callback.from_user.id, nx=True, ex=NUDGE_COOLDOWN):
        hours = max(1, math.ceil(redis_client.ttl(key) / 3600))
        return await callback.message.edit_text(text=format_html(texts.nudge_cooldown, hours=hours),
                                                reply_markup=back)

    stats = await send_many([
        member_reminder(member.user_id, room, missing[member.user_id],
                        await language_return_dataclass(redis_client, member.language), nudge=True)
        for member in targets
    ])
    logger.info(f'The owner of the room [{room_number}] reminded {stats.delivered} of {len(targets)} players')
    unnamed = lang.formatter.name_is_not_specified
    names = '\n'.join(f'• {get_full_name(member) or unnamed}'
                      for member in targets if member.user_id not in stats.blocked_ids)
    await callback.message.edit_text(text=format_html(texts.nudge_sent, names=names), reply_markup=back)


@router.callback_query(F.data.regexp(REMOVE_LIST.pattern), RoomAccess('owner'))
async def choose_member_to_remove(callback: types.CallbackQuery,
                                  session: AsyncSession,
                                  lang: TranslationMainSchema,
                                  room_number: int):
    room = await RoomRepo(session).get(room_number)
    if room.is_closed:
        return await show_room_menu(callback, session, lang, room_number)

    page = int(REMOVE_LIST.match(callback.data).group(1) or 1)
    await _show_remove_list(callback, room, lang, page)


@router.callback_query(F.data.regexp(KICK.pattern), RoomAccess('owner'))
async def remove_member(callback: types.CallbackQuery,
                        session: AsyncSession,
                        lang: TranslationMainSchema,
                        room_number: int):
    rooms = RoomRepo(session)
    room = await rooms.get(room_number)
    if room.is_closed:
        return await show_room_menu(callback, session, lang, room_number)

    confirmed, user_id = KICK.match(callback.data).groups()
    target = next((member for member in _removable_members(room) if member.user_id == int(user_id)), None)
    if target is None:
        return await _show_remove_list(callback, room, lang, page=1)

    texts = lang.messages.rooms_menu.members
    name = get_full_name(target) or lang.formatter.name_is_not_specified
    if not confirmed:
        return await callback.message.edit_text(
            text=format_html(texts.remove_confirm, name=name, room_name=room.name),
            reply_markup=generate_inline_keyboard({
                lang.buttons.confirm_button: f'room_kick-yes-{target.user_id}_{room_number}',
                lang.buttons.return_back_button: f'room_remove-member_{room_number}',
            }),
        )

    await rooms.remove_member(target.user_id, room_number)
    logger.info(f'The owner [{callback.from_user.id}] removed [{target.user_id}] from the room [{room_number}]')
    await callback.message.edit_text(text=format_html(texts.removed, name=name, room_name=room.name),
                                     reply_markup=back_keyboard(lang, f'room_member-list_{room_number}'))
    await _tell_removed_member(target, room)
    await refresh_cards(room_number)


def _can_remove_members(room: Room) -> bool:
    return not room.is_closed and bool(_removable_members(room))


def _removable_members(room: Room) -> list[User]:
    return [member for member in room.members if member.user_id != room.owner_id]


async def _show_remove_list(callback: types.CallbackQuery, room: Room, lang: TranslationMainSchema,
                            page: int) -> None:
    texts = lang.messages.rooms_menu.members
    candidates = _removable_members(room)
    if not candidates:
        await callback.message.edit_text(text=texts.nobody_to_remove,
                                         reply_markup=back_keyboard(lang, f'room_member-list_{room.number}'))
        return

    keyboard = member_keyboard(
        candidates, lang, page,
        label=lambda name: f'❌ {name}',
        member_data=lambda member: f'room_kick-{member.user_id}_{room.number}',
        page_data=lambda target: f'room_remove-member-p{target}_{room.number}',
        back_data=f'room_member-list_{room.number}')
    await callback.message.edit_text(text=format_html(texts.remove_choose, room_name=room.name),
                                     reply_markup=keyboard)


def member_keyboard(members: list[User], lang: TranslationMainSchema, page: int,
                    label: Callable[[str], str], member_data: Callable[[User], str],
                    page_data: Callable[[int], str], back_data: str) -> InlineKeyboardMarkup:
    """One button per member, MEMBER_PAGE_SIZE a page, then the pages and "Back"."""
    pages = max(1, math.ceil(len(members) / MEMBER_PAGE_SIZE))
    page = min(max(page, 1), pages)
    builder = InlineKeyboardBuilder()
    start = (page - 1) * MEMBER_PAGE_SIZE
    for member in members[start:start + MEMBER_PAGE_SIZE]:
        name = get_full_name(member) or lang.formatter.name_is_not_specified
        builder.row(InlineKeyboardButton(text=label(name), callback_data=member_data(member)))
    if pages > 1:
        def page_button(text: str, target: int) -> InlineKeyboardButton:
            if 1 <= target <= pages:
                return InlineKeyboardButton(text=text, callback_data=page_data(target))
            return InlineKeyboardButton(text='  ', callback_data=INERT_CALLBACK)
        builder.row(page_button('◀️', page - 1),
                    InlineKeyboardButton(text=f'({page}/{pages})', callback_data=INERT_CALLBACK),
                    page_button('➡️', page + 1))
    builder.row(InlineKeyboardButton(text=lang.buttons.return_back_button, callback_data=back_data))
    return builder.as_markup()


async def _tell_removed_member(member: User, room: Room) -> None:
    lang = await language_return_dataclass(get_redis_client(), member.language)
    await safe_send_message(
        user_id=member.user_id,
        text=format_html(lang.messages.rooms_menu.members.removed_notice, room_name=room.name),
        reply_markup=generate_inline_keyboard({lang.buttons.menu: 'root_menu'}),
    )


def _member_name(member: User, unnamed: str) -> SafeHtml:
    """@username - First Last, of what is known; unnamed for a member with neither a first name nor a username."""
    username = f'@{escape(member.username)}' if member.username else ''
    name = ''
    if member.first_name:
        name = ' '.join(escape(part) for part in (member.first_name, member.last_name) if part)
    return SafeHtml(' - '.join(part for part in (username, name) if part) or escape(unnamed))


def _generate_user_name_list(members, unnamed: str = '?', marks: dict[int, str] | None = None,
                             owner_id: int | None = None) -> SafeHtml:
    """One numbered line per member; marks are put before the names, the owner is marked with a crown."""
    lines = []
    for number, member in enumerate(members, start=1):
        signs = (marks.get(member.user_id) if marks else None,
                 OWNER_MARK if owner_id is not None and member.user_id == owner_id else None)
        prefix = ''.join(f'{sign} ' for sign in signs if sign)
        lines.append(f'{number}) {prefix}{_member_name(member, unnamed)}\n')
    return SafeHtml(''.join(lines))
