"""Delivery mode of a room (owner): gifts by post or in person, until the draw."""
import logging

from aiogram import Router, types
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.filters.rooms import RoomAccess, room_action
from app.bot.formatting import format_html
from app.bot.handlers.formatters import delivery_mode_line
from app.bot.keyboards.common import back_keyboard, generate_inline_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.core.database.models import DELIVERY_IN_PERSON, DELIVERY_MAIL
from app.core.database.repo.game_result import GameResultRepo
from app.core.database.repo.rooms import RoomRepo

logger = logging.getLogger(__name__)
router = Router()

MODE_OF_ACTION = {'delivery-mail': DELIVERY_MAIL, 'delivery-in-person': DELIVERY_IN_PERSON}


@router.callback_query(room_action('change-delivery'), RoomAccess('owner'))
async def delivery_menu(callback: types.CallbackQuery,
                        session: AsyncSession,
                        lang: TranslationMainSchema,
                        room_number: int):
    if await _draw_held(session, room_number):
        return await _show_locked(callback, lang, room_number)

    room = await RoomRepo(session).get(room_number)
    await callback.message.edit_text(
        text=format_html(lang.messages.rooms_menu.change_delivery.menu,
                         room_name=room.name, current=delivery_mode_line(room, lang)),
        reply_markup=generate_inline_keyboard({
            lang.buttons.delivery_mail: f'room_delivery-mail_{room_number}',
            lang.buttons.delivery_in_person: f'room_delivery-in-person_{room_number}',
            lang.buttons.return_back_button: f'room_config_{room_number}',
        }),
    )


@router.callback_query(room_action('delivery-mail'), RoomAccess('owner'))
@router.callback_query(room_action('delivery-in-person'), RoomAccess('owner'))
async def set_delivery_mode(callback: types.CallbackQuery,
                            session: AsyncSession,
                            lang: TranslationMainSchema,
                            room_number: int):
    if await _draw_held(session, room_number):
        return await _show_locked(callback, lang, room_number)

    action = callback.data.removeprefix('room_').rsplit('_', 1)[0]
    rooms = RoomRepo(session)
    await rooms.update(room_number, delivery_mode=MODE_OF_ACTION[action])
    room = await rooms.get(room_number)
    logger.info(f'The delivery mode of the room [{room_number}] is now {room.delivery_mode}')
    await callback.message.edit_text(
        text=format_html(lang.messages.rooms_menu.change_delivery.changed,
                         current=delivery_mode_line(room, lang)),
        reply_markup=back_keyboard(lang, f'room_config_{room_number}'),
    )


async def _draw_held(session: AsyncSession, room_number: int) -> bool:
    return await GameResultRepo(session).get_room_id_count(room_id=room_number) > 0


async def _show_locked(callback: types.CallbackQuery, lang: TranslationMainSchema, room_number: int) -> None:
    await callback.message.edit_text(text=lang.messages.rooms_menu.change_delivery.locked,
                                     reply_markup=back_keyboard(lang, f'room_menu_{room_number}'))
