import logging

from aiogram import F, Router, types
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.utils import reply_text_too_long, safe_delete_message
from app.bot.validation import WISH_MAX_LENGTH
from app.bot.formatting import format_html
from app.bot.filters.rooms import RoomAccess
from app.bot.keyborads.common import generate_inline_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.states.wishes_states import ChangeWish
from app.core.database.repo.rooms import RoomRepo
from app.core.database.repo.wishes import WishRepo

logger = logging.getLogger(__name__)
router = Router()


@router.callback_query(F.data.startswith('room_show-wish'), RoomAccess('member'))
async def show_wishes(callback: types.CallbackQuery,
                      session: AsyncSession,
                      lang: TranslationMainSchema,
                      room_number: int):
    change_wish_button = lang.buttons.wishes_menu.change_wish
    return_back_button = lang.buttons.return_back_button
    keyboard_inline = generate_inline_keyboard(
        {
            change_wish_button: f"room_change-wish_{room_number}",
            return_back_button: f"room_menu_{room_number}",

        }
    )

    user_id = callback.message.chat.id
    wishes = await WishRepo(session).get(user_id, room_number)

    message_text = format_html(lang.messages.wishes_menu.your_wishes,
        wishes=wishes or lang.formatter.wish_is_not_specified
    )
    await callback.message.edit_text(text=message_text,
                            reply_markup=keyboard_inline)


@router.callback_query(F.data.startswith('room_change-wish'), RoomAccess('member'))
async def update_wishes(callback: types.CallbackQuery,
                        state: FSMContext,
                        lang: TranslationMainSchema,
                        room_number: int):
    await state.update_data(room_number=room_number)

    cancel_button = lang.buttons.cancel_button
    keyboard_inline = generate_inline_keyboard(
        {cancel_button: 'cancel'}
    )

    message_text = lang.messages.wishes_menu.new_wishes

    initial_bot_message = await callback.message.edit_text(
        text=message_text,
        reply_markup=keyboard_inline)

    await state.update_data(bot_message_id=initial_bot_message)
    await state.set_state(ChangeWish.waiting_for_wishes)


@router.message(ChangeWish.waiting_for_wishes, F.text, RoomAccess('member'))
async def process_updating_wishes(
        message: types.Message,
        state: FSMContext,
        session: AsyncSession,
        lang: TranslationMainSchema):
    state_data = await state.get_data()
    room_number = state_data['room_number']
    bot_message = state_data['bot_message_id']
    wish = message.text
    user_id = message.chat.id

    await safe_delete_message(message, log_prefix="process_updating_wishes")
    if len(wish) > WISH_MAX_LENGTH:
        return await reply_text_too_long(bot_message, lang, WISH_MAX_LENGTH)

    keyboard_inline = generate_inline_keyboard(
        {
            lang.buttons.return_back_button: f"room_menu_{room_number}",
        }
    )
    await WishRepo(session).create_or_update_wish_for_room(
        wish=wish,
        user_id=user_id,
        room_id=room_number
    )

    room = await RoomRepo(session).get(room_number)
    await state.clear()

    message_text = format_html(lang.messages.wishes_menu.changed_wishes,
        room_name=room.name, wish=wish
    )
    await bot_message.edit_text(text=message_text,
                                reply_markup=keyboard_inline)
