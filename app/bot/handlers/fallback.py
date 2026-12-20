"""
Handlers of the last resort: they get only the updates that no other router
took. Register this router after all the others.
"""
import logging

from aiogram import F, Router, types
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext

from app.bot.keyboards.common import back_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.states.admin_states import Broadcast
from app.bot.states.communication_states import (MessageToRecipient,
                                                 MessageToSanta)
from app.bot.states.profiles_states import (ChangeAddress, ChangePhoneNumber,
                                            ChangeUserName)
from app.bot.states.rooms_states import (ChangeBudget, ChangeOwner,
                                         ChangeRoomName, CreateRoom,
                                         DeleteRoom, JoinRoom)
from app.bot.states.start_game_states import DateTimePicker
from app.bot.states.wishes_states import ChangeWish

logger = logging.getLogger(__name__)
router = Router()


@router.callback_query(F.data == 'ignore')
async def ignore_callback(callback: types.CallbackQuery):
    """Buttons that only show something (calendar fillers, page counters);
    the answer is sent by AutoCallbackAnswerMiddleware."""

# States in which the bot waits for a text message from the user.
TEXT_INPUT_STATES = (
    CreateRoom.waiting_for_room_name,
    CreateRoom.waiting_for_room_budget,
    CreateRoom.waiting_for_room_wishes,
    JoinRoom.waiting_for_room_number,
    JoinRoom.waiting_for_wishes,
    ChangeRoomName.waiting_for_room_name,
    ChangeBudget.waiting_for_budget,
    ChangeOwner.waiting_for_owner_name,
    DeleteRoom.waiting_conformation,
    ChangeAddress.waiting_for_address_information,
    ChangeUserName.waiting_for_first_name,
    ChangeUserName.waiting_for_last_name,
    ChangePhoneNumber.waiting_for_phone_number,
    ChangeWish.waiting_for_wishes,
    MessageToSanta.waiting_message,
    MessageToRecipient.waiting_message,
    Broadcast.waiting_text,
)

# States whose text handlers check RoomAccess: a text that reaches this
# router means the user lost access during the flow (the room was deleted,
# given to another owner, ...).
ROOM_GUARDED_STATES = (
    ChangeRoomName.waiting_for_room_name,
    ChangeBudget.waiting_for_budget,
    ChangeOwner.waiting_for_owner_name,
    DeleteRoom.waiting_conformation,
    ChangeWish.waiting_for_wishes,
    MessageToSanta.waiting_message,
    MessageToRecipient.waiting_message,
    DateTimePicker.picking_datetime,
)


@router.message(StateFilter(*ROOM_GUARDED_STATES), F.text)
async def room_access_lost(message: types.Message,
                           state: FSMContext,
                           lang: TranslationMainSchema):
    """End the flow instead of ignoring every answer of the user."""
    logger.info(f"User [{message.from_user.id}] lost access during {await state.get_state()}")
    await state.clear()
    await message.answer(text=lang.messages.validation.room_unavailable, reply_markup=back_keyboard(lang))


@router.message(StateFilter(*TEXT_INPUT_STATES), ~F.text)
async def non_text_input(message: types.Message,
                         lang: TranslationMainSchema):
    """A sticker, photo, etc. was sent where text is expected: the state is kept."""
    await message.answer(text=lang.messages.validation.text_expected)


@router.callback_query(F.data.regexp(r'^room_[\w-]+_\d+$'))
async def room_unavailable(callback: types.CallbackQuery,
                           lang: TranslationMainSchema):
    """
    A room button nobody handled: the room was deleted or the user has no
    access to it anymore (old messages keep their buttons).
    """
    logger.info(f"Unhandled room callback {callback.data!r} from {callback.from_user.id}")
    if not isinstance(callback.message, types.Message):
        return
    await callback.message.edit_text(text=lang.messages.validation.room_unavailable,
                                     reply_markup=back_keyboard(lang))
