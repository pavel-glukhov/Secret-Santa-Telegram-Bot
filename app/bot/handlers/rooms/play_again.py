"""
"Play again" (owner, after the draw): a new room with the same name, budget
and delivery mode. The former members are invited, not added. The draw avoids
the pairs of the finished game (rooms.previous_id).
"""
import logging

from aiogram import Router, types
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.communication.telegram_messaging import broadcaster
from app.bot.filters.rooms import RoomAccess, room_action
from app.bot.formatting import format_html
from app.bot.handlers.formatters import get_full_name
from app.bot.handlers.rooms.create_new_room import limit_reached, limit_text
from app.bot.handlers.rooms.rooms_general_menu import show_room_menu
from app.bot.keyboards.common import back_keyboard, generate_inline_keyboard
from app.bot.languages.loader import language_return_dataclass
from app.bot.languages.schemes import TranslationMainSchema
from app.core.database.repo.game_result import GameResultRepo
from app.core.database.repo.rooms import RoomRepo
from app.core.database.repo.users import UserRepo
from app.core.database.repo.wishes import WishRepo
from app.core.redis import get_redis_client

logger = logging.getLogger(__name__)
router = Router()


@router.callback_query(room_action('play-again'), RoomAccess('owner'))
async def play_again_confirm(callback: types.CallbackQuery,
                             session: AsyncSession,
                             lang: TranslationMainSchema,
                             room_number: int):
    if not await _draw_held(session, room_number):
        return await show_room_menu(callback, session, lang, room_number)
    if await limit_reached(session, callback.from_user.id):
        return await callback.message.edit_text(text=limit_text(lang),
                                                reply_markup=back_keyboard(lang, f'room_menu_{room_number}'))

    room = await RoomRepo(session).get(room_number)
    await callback.message.edit_text(
        text=format_html(lang.messages.rooms_menu.play_again.confirm, room_name=room.name, budget=room.budget),
        reply_markup=generate_inline_keyboard({
            lang.buttons.room_menu.user_room_buttons.play_again_yes: f'room_play-again-yes_{room_number}',
            lang.buttons.return_back_button: f'room_menu_{room_number}',
        }),
    )


@router.callback_query(room_action('play-again-yes'), RoomAccess('owner'))
async def play_again(callback: types.CallbackQuery,
                     session: AsyncSession,
                     lang: TranslationMainSchema,
                     room_number: int):
    if not await _draw_held(session, room_number):
        return await show_room_menu(callback, session, lang, room_number)
    owner_id = callback.from_user.id
    if await limit_reached(session, owner_id):
        return await callback.message.edit_text(text=limit_text(lang),
                                                reply_markup=back_keyboard(lang, f'room_menu_{room_number}'))

    rooms = RoomRepo(session)
    old_room = await rooms.get(room_number)
    former_members = [member for member in old_room.members if member.user_id != owner_id]
    owner = await UserRepo(session).get_user_or_none(owner_id)
    # an owner who only organized the game organizes the new one too
    wish = (await WishRepo(session).get(owner_id, room_number) or lang.formatter.wish_is_not_specified
            if old_room.owner_plays else None)
    room = await rooms.create(name=old_room.name, owner_id=owner_id, budget=old_room.budget,
                              user_wish=wish, delivery_mode=old_room.delivery_mode,
                              owner_plays=old_room.owner_plays, previous_id=old_room.id)
    logger.info(f'The room [{room.number}] has been created by {owner_id} to play room [{room_number}] again')

    redis_client = get_redis_client()
    owner_name = get_full_name(owner) if owner else None
    invitations = []
    for member in former_members:
        member_lang = await language_return_dataclass(redis_client, member.language)
        invitations.append({
            'user_id': member.user_id,
            'text': format_html(member_lang.messages.rooms_menu.play_again.invitation,
                                owner_name=owner_name or member_lang.formatter.name_is_not_specified,
                                room_name=room.name, budget=room.budget),
            'reply_markup': generate_inline_keyboard(
                {member_lang.buttons.enter_to_joined_room: f'room_invite_{room.number}'}),
        })
    delivered = await broadcaster(invitations) if invitations else 0

    await callback.message.edit_text(
        text=format_html(lang.messages.rooms_menu.play_again.done,
                         room_name=room.name, room_number=room.number, count=delivered),
        reply_markup=generate_inline_keyboard({
            lang.buttons.room_menu.subscribe.to_room: f'room_menu_{room.number}',
            lang.buttons.menu: 'root_menu',
        }),
    )


async def _draw_held(session: AsyncSession, room_number: int) -> bool:
    return await GameResultRepo(session).get_room_id_count(room_number) > 0
