import logging

from aiogram import Router, types
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.communication.group_cards import refresh_cards
from app.bot.communication.room_notices import tell_owner_about_member
from app.bot.filters.rooms import RoomAccess, room_action
from app.bot.formatting import format_html
from app.bot.keyboards.common import back_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.core.database.repo.rooms import RoomRepo
from app.core.database.repo.users import UserRepo

logger = logging.getLogger(__name__)
router = Router()


@router.callback_query(room_action('exit'), RoomAccess('member', allow_owner=False))
async def left_room(callback: types.CallbackQuery,
                    session: AsyncSession,
                    lang: TranslationMainSchema,
                    room_number: int):
    user_id = callback.from_user.id
    rooms = RoomRepo(session)
    room = await rooms.get(room_number)
    await rooms.remove_member(user_id, room_number)
    logger.info(f'The user [{user_id}] left the room [{room_number}]')

    texts = lang.messages.rooms_menu.unsubscribe
    await callback.message.edit_text(
        text=format_html(texts.unsubscribe_first_msg, room_number=room_number),
    )
    await callback.message.answer(
        text=format_html(texts.unsubscribe_second_msg, room_number=room_number),
        reply_markup=back_keyboard(lang),
    )
    await tell_owner_about_member(session, room, await UserRepo(session).get_user_or_none(user_id), joined=False)
    await refresh_cards(room_number)
