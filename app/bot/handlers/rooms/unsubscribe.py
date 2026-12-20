import logging

from aiogram import F, Router, types
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.formatting import format_html
from app.bot.filters.rooms import RoomAccess
from app.bot.keyboards.common import generate_inline_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.core.database.repo.rooms import RoomRepo

logger = logging.getLogger(__name__)
router = Router()


@router.callback_query(F.data.startswith('room_exit'), RoomAccess('member', allow_owner=False))
async def left_room(callback: types.CallbackQuery,
                    session: AsyncSession,
                    lang: TranslationMainSchema,
                    room_number: int):
    user_id = callback.message.chat.id
    await RoomRepo(session).remove_member(user_id, room_number)

    return_back_button = lang.buttons.return_back_button
    keyboard_inline = generate_inline_keyboard(
        {
            return_back_button: "root_menu",
        }
    )
    message_text = format_html(lang.messages.rooms_menu.unsubscribe.unsubscribe_first_msg,
        room_number=room_number
    )

    await callback.message.edit_text(
        text=message_text,
    )
    message_text = format_html(lang.messages.rooms_menu.unsubscribe.unsubscribe_second_msg,
        room_number=room_number
    )

    await callback.message.answer(
        text=message_text,
        reply_markup=keyboard_inline,
    )
    logger.info(
        f'The user[{callback.message.chat.id}]'
        f' left from the room[{room_number}]'
    )
