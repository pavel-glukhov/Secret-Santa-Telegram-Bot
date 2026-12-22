"""ChangeOwner flow (owner): the username of the member who becomes the owner."""
import logging

from aiogram import F, Router, types
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.filters.rooms import RoomAccess, room_action
from app.bot.formatting import format_html
from app.bot.keyboards.common import back_keyboard, cancel_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.prompt import edit_prompt, start_flow
from app.bot.states.rooms_states import ChangeOwner
from app.bot.utils import safe_delete_message
from app.core.config.app_config import load_config
from app.core.database.repo.rooms import RoomRepo
from app.core.database.repo.users import UserRepo

logger = logging.getLogger(__name__)
router = Router()


@router.callback_query(room_action('change-owner'), RoomAccess('owner'))
async def change_room_owner(callback: types.CallbackQuery,
                            state: FSMContext,
                            lang: TranslationMainSchema,
                            room_number: int):
    await start_flow(callback, state, ChangeOwner.waiting_for_owner_name,
                     lang.messages.rooms_menu.change_owner.change_owner_room_first_msg, cancel_keyboard(lang),
                     room_number=room_number)


@router.message(ChangeOwner.waiting_for_owner_name, F.text, RoomAccess('owner'))
async def process_changing_owner(message: types.Message,
                                 state: FSMContext,
                                 session: AsyncSession,
                                 lang: TranslationMainSchema):
    username = message.text.strip().removeprefix('@')
    await safe_delete_message(message, log_prefix="process_changing_owner")
    previous_owner = message.from_user.id
    room_number = (await state.get_data())['room_number']
    texts = lang.messages.rooms_menu.change_owner
    rooms = RoomRepo(session)

    organized = not (await rooms.get(room_number)).owner_plays
    back = back_keyboard(lang, f"room_menu_{room_number}")
    user = await UserRepo(session).get_user_or_none(username)
    if not user:
        text = texts.user_is_not_exist
    elif (user.user_id == previous_owner
          or await rooms.get_count_user_rooms(user.user_id) >= load_config().room.user_rooms_count
          or not await rooms.change_owner(username, room_number)):
        text = texts.error
    else:
        # an organizer who did not play has left the room
        text = format_html(texts.organizer_left if organized else texts.change_owner_room_second_msg,
                           new_owner=f'@{user.username}')
        logger.info(f'The owner [{previous_owner}] of the room [{room_number}] '
                    f'has been changed to [{user.user_id}]')
        if organized:
            back = back_keyboard(lang, 'root_menu')

    await edit_prompt(state, message, text, back)
    await state.clear()
