import logging

from aiogram import Router, types
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.filters.rooms import RoomAccess, room_action
from app.bot.handlers.rooms.create_new_room import limit_reached, limit_text
from app.bot.handlers.rooms.rooms_general_menu import show_room_menu
from app.bot.keyboards.common import generate_inline_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.core.database.repo.game_result import GameResultRepo
from app.core.database.repo.rooms import RoomRepo

logger = logging.getLogger(__name__)
router = Router()


@router.callback_query(room_action('activate'), RoomAccess('owner'))
async def activate_room(callback: types.CallbackQuery,
                        session: AsyncSession,
                        lang: TranslationMainSchema,
                        room_number: int):
    """Reopen a room closed for lack of players. A room after a draw stays
    closed: a second draw would mix its results with the first one."""
    rooms = RoomRepo(session)
    room = await rooms.get(room_number)
    if not room.is_closed or await GameResultRepo(session).get_room_id_count(room_id=room_number) > 0:
        logger.warning(f'Room [{room_number}] cannot be activated: it is open or had a draw')
        await show_room_menu(callback, session, lang, room_number)
        return

    back = generate_inline_keyboard(
        {lang.buttons.room_menu.main_buttons.return_to_room_menu: f'room_menu_{room_number}'})
    # a closed room takes no place in the limit, an open one does
    if await limit_reached(session, callback.from_user.id):
        await callback.message.edit_text(text=limit_text(lang), reply_markup=back)
        return

    await rooms.update(room_number, closed_at=None, is_closed=False)
    await callback.message.edit_text(text=lang.messages.rooms_menu.activate.activate_msg, reply_markup=back)
