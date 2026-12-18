import logging

from aiogram import F, Router, types
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.formatting import format_html
from app.bot.filters.rooms import RoomAccess
from app.bot.keyborads.common import generate_inline_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.states.rooms_states import DeleteRoom
from app.bot.utils import safe_delete_message
from app.core.database.repo.rooms import RoomRepo
from app.core.scheduler.operations import TaskScheduler

logger = logging.getLogger(__name__)
router = Router()


@router.callback_query(F.data.startswith('room_delete'), RoomAccess('owner'))
async def delete_room(callback: types.CallbackQuery,
                      state: FSMContext,
                      lang: TranslationMainSchema,
                      room_number: int):
    await state.update_data(room_number=room_number)
    await state.update_data(question_message_id=callback.message.message_id)
    cancel_button = lang.buttons.cancel_button

    keyboard_inline = generate_inline_keyboard(
        {cancel_button: 'cancel'})

    message_text = format_html(lang.messages.rooms_menu.delete_room.delete_room_first_msg,
        room_number=room_number
    )

    initial_bot_message = await callback.message.edit_text(text=message_text,
                                                           reply_markup=keyboard_inline)

    await state.update_data(bot_message_id=initial_bot_message)
    await state.set_state(DeleteRoom.waiting_conformation)


@router.message(lambda message: message.text.lower() not in ['confirm'],
                StateFilter(DeleteRoom.waiting_conformation),
                RoomAccess('owner'))
async def process_delete_room_invalid(message: types.Message,
                                      state: FSMContext,
                                      lang: TranslationMainSchema):
    state_data = await state.get_data()
    room_number = state_data['room_number']
    cancel_button = lang.buttons.cancel_button

    keyboard_inline = generate_inline_keyboard(
        {cancel_button: 'cancel'}
    )

    logger.info('Incorrect confirmation'
                f' command from [{message.from_user.id}]')
    await safe_delete_message(message, log_prefix="process_delete_room_invalid")
    bot_message = state_data['bot_message_id']

    message_text = format_html(lang.messages.rooms_menu.delete_room.error_command_verif,
        room_number=room_number
    )

    await bot_message.edit_text(
        text=message_text,
        reply_markup=keyboard_inline
    )


@router.message(lambda message: message.text.lower() in ['confirm'],
                StateFilter(DeleteRoom.waiting_conformation),
                RoomAccess('owner'))
async def completed_process_delete_room(message: types.Message,
                                        state: FSMContext,
                                        session: AsyncSession,
                                        lang: TranslationMainSchema):
    state_data = await state.get_data()
    await safe_delete_message(message, log_prefix="completed_process_delete_room")
    bot_message = state_data['bot_message_id']
    room_number = state_data['room_number']

    return_back_button = lang.buttons.return_back_button
    keyboard_inline = generate_inline_keyboard(
        {
            return_back_button: "root_menu",
        }
    )
    is_room_deleted = await RoomRepo(session).delete(room_number=room_number)

    if is_room_deleted:
        TaskScheduler().remove_task(room_number)
        message_text = lang.messages.rooms_menu.delete_room.delete_room_second_msg
        await bot_message.edit_text(
            text=message_text,
            reply_markup=keyboard_inline
        )

        logger.info(
            f'The user [{message.from_user.id}]'
            f' removed the room [{room_number}]'
        )
    else:
        message_text = lang.messages.rooms_menu.delete_room.error

        await bot_message.edit_text(
            text=message_text,
            reply_markup=keyboard_inline
        )
        logger.info(
            f'The room [{room_number}]'
            'was not removed removed'
            f' by[{message.from_user.id}] '
        )

    await state.clear()
