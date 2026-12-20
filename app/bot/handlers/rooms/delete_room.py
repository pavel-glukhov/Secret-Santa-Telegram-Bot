"""DeleteRoom flow (owner): the room is deleted after the confirmation word."""
import logging

from aiogram import F, Router, types
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.filters.rooms import RoomAccess, room_action
from app.bot.formatting import format_html
from app.bot.keyboards.common import back_keyboard, cancel_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.prompt import edit_prompt, start_flow
from app.bot.states.rooms_states import DeleteRoom
from app.bot.utils import safe_delete_message
from app.core.database.repo.rooms import RoomRepo
from app.core.scheduler.operations import TaskScheduler

logger = logging.getLogger(__name__)
router = Router()

# the word every translation asks to type
CONFIRMATION_WORD = 'confirm'


@router.callback_query(room_action('delete'), RoomAccess('owner'))
async def delete_room(callback: types.CallbackQuery,
                      state: FSMContext,
                      lang: TranslationMainSchema,
                      room_number: int):
    await start_flow(callback, state, DeleteRoom.waiting_conformation,
                     format_html(lang.messages.rooms_menu.delete_room.delete_room_first_msg, room_number=room_number),
                     cancel_keyboard(lang),
                     room_number=room_number)


@router.message(DeleteRoom.waiting_conformation, F.text, RoomAccess('owner'))
async def process_delete_room(message: types.Message,
                              state: FSMContext,
                              session: AsyncSession,
                              lang: TranslationMainSchema):
    confirmed = message.text.strip().lower() == CONFIRMATION_WORD
    await safe_delete_message(message, log_prefix="process_delete_room")
    room_number = (await state.get_data())['room_number']
    texts = lang.messages.rooms_menu.delete_room
    user_id = message.from_user.id

    if not confirmed:
        logger.info(f'Incorrect deletion confirmation from [{user_id}]')
        return await edit_prompt(state, message,
                                 format_html(texts.error_command_verif, room_number=room_number),
                                 cancel_keyboard(lang))

    if await RoomRepo(session).delete(room_number=room_number):
        TaskScheduler().remove_room_tasks(room_number)
        logger.info(f'The user [{user_id}] removed the room [{room_number}]')
        text = texts.delete_room_second_msg
    else:
        logger.info(f'The room [{room_number}] was not removed by [{user_id}]')
        text = texts.error

    await edit_prompt(state, message, text, back_keyboard(lang))
    await state.clear()
