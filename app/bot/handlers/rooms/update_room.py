"""ChangeRoomName flow (owner): the new room name."""
import logging

from aiogram import F, Router, types
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.filters.rooms import RoomAccess, room_action
from app.bot.formatting import format_html
from app.bot.keyboards.common import back_keyboard, cancel_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.prompt import edit_prompt, start_flow
from app.bot.states.rooms_states import ChangeRoomName
from app.bot.utils import safe_delete_message
from app.bot.validation import ROOM_NAME_MAX_LENGTH
from app.core.database.repo.rooms import RoomRepo

logger = logging.getLogger(__name__)
router = Router()


@router.callback_query(room_action('change-name'), RoomAccess('owner'))
async def update_room_name(callback: types.CallbackQuery,
                           state: FSMContext,
                           lang: TranslationMainSchema,
                           room_number: int):
    await start_flow(callback, state, ChangeRoomName.waiting_for_room_name,
                     lang.messages.rooms_menu.update_room.update_room_first_msg, cancel_keyboard(lang),
                     room_number=room_number)


@router.message(ChangeRoomName.waiting_for_room_name, F.text, RoomAccess('owner'))
async def update_room_name_get_value(message: types.Message,
                                     state: FSMContext,
                                     session: AsyncSession,
                                     lang: TranslationMainSchema):
    new_room_name = message.text
    await safe_delete_message(message, log_prefix="update_room_name_get_value")
    texts = lang.messages.rooms_menu.update_room

    if len(new_room_name) > ROOM_NAME_MAX_LENGTH:
        return await edit_prompt(state, message, lang.messages.validation.long_room_name, cancel_keyboard(lang))

    room_number = (await state.get_data())['room_number']
    await RoomRepo(session).update(room_number=room_number, name=new_room_name)
    logger.info(f'The user [{message.from_user.id}] changed the name of the room [{room_number}]')

    await edit_prompt(state, message,
                      format_html(texts.update_room_second_msg, new_room_name=new_room_name),
                      back_keyboard(lang, f"room_config_{room_number}"))
    await state.clear()
