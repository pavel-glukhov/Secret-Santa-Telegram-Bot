"""CreateRoom flow: name -> budget -> the owner's wish -> the room."""
import logging

from aiogram import F, Router, types
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.formatting import format_html
from app.bot.keyboards.common import back_keyboard, cancel_keyboard, generate_inline_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.prompt import edit_prompt, start_prompt
from app.bot.states.rooms_states import CreateRoom
from app.bot.utils import prompt_text_too_long, safe_delete_message
from app.bot.validation import (ROOM_BUDGET_MAX_LENGTH, ROOM_NAME_MAX_LENGTH,
                                WISH_MAX_LENGTH)
from app.core.config.app_config import load_config
from app.core.database.repo.rooms import RoomRepo

logger = logging.getLogger(__name__)
router = Router()


@router.callback_query(F.data == 'menu_create_new_room')
async def create_room(callback: types.CallbackQuery,
                      state: FSMContext,
                      session: AsyncSession,
                      lang: TranslationMainSchema,
                      event_from_user: types.User):
    if await _limit_reached(session, event_from_user.id):
        return await callback.message.edit_text(text=_limit_text(lang), reply_markup=back_keyboard(lang))

    prompt = await callback.message.edit_text(
        text=lang.messages.rooms_menu.create_new_room.create_new_room_first_msg,
        reply_markup=cancel_keyboard(lang)
    )
    await start_prompt(state, prompt)
    await state.set_state(CreateRoom.waiting_for_room_name)


@router.message(CreateRoom.waiting_for_room_name, F.text)
async def process_name(message: types.Message,
                       state: FSMContext,
                       lang: TranslationMainSchema):
    room_name = message.text
    await safe_delete_message(message, log_prefix="process_name")
    texts = lang.messages.rooms_menu.create_new_room

    if len(room_name) > ROOM_NAME_MAX_LENGTH:
        return await edit_prompt(state, message, texts.long_room_name, cancel_keyboard(lang))

    await state.update_data(room_name=room_name)
    await state.set_state(CreateRoom.waiting_for_room_budget)
    await edit_prompt(state, message,
                      format_html(texts.create_new_room_second_msg, room_name=room_name),
                      cancel_keyboard(lang))


@router.message(CreateRoom.waiting_for_room_budget, F.text)
async def process_budget(message: types.Message,
                         state: FSMContext,
                         lang: TranslationMainSchema):
    room_budget = message.text
    await safe_delete_message(message, log_prefix="process_budget")
    texts = lang.messages.rooms_menu.create_new_room

    if len(room_budget) > ROOM_BUDGET_MAX_LENGTH:
        logger.info(f'Too long budget from [{message.from_user.id}]')
        return await edit_prompt(state, message, texts.long_budget, cancel_keyboard(lang))

    await state.update_data(room_budget=room_budget)
    await state.set_state(CreateRoom.waiting_for_room_wishes)
    await edit_prompt(state, message,
                      format_html(texts.create_new_room_third_msg, room_budget=room_budget),
                      cancel_keyboard(lang))


@router.message(CreateRoom.waiting_for_room_wishes, F.text)
async def process_wishes(message: types.Message,
                         state: FSMContext,
                         session: AsyncSession,
                         lang: TranslationMainSchema):
    wish = message.text
    await safe_delete_message(message, log_prefix="process_wishes")
    if len(wish) > WISH_MAX_LENGTH:
        return await prompt_text_too_long(state, message, lang, WISH_MAX_LENGTH)

    owner_id = message.from_user.id
    if await _limit_reached(session, owner_id):
        # the user may have received rooms (owner transfer) since the flow started
        await edit_prompt(state, message, _limit_text(lang), back_keyboard(lang))
        return await state.clear()

    state_data = await state.get_data()
    room = await RoomRepo(session).create(user_wish=wish,
                                          owner_id=owner_id,
                                          name=state_data['room_name'],
                                          budget=state_data['room_budget'])
    logger.info(f'The new room "{room.number}" has been created by {owner_id}')

    texts = lang.messages.rooms_menu.create_new_room
    await edit_prompt(state, message,
                      format_html(texts.create_new_room_forth_msg, room_name=room.name, room_number=room.number))
    await state.clear()

    invitation_url = f"https://t.me/{load_config().bot.telegram_login}?start=room_{room.number}"
    await message.answer(text=format_html(texts.join_room_url, url=invitation_url))
    await message.answer(
        text=texts.create_new_room_additional_msg,
        reply_markup=generate_inline_keyboard({lang.buttons.room_menu.main_buttons.menu: 'root_menu'}),
    )


async def _limit_reached(session: AsyncSession, user_id: int) -> bool:
    return await RoomRepo(session).get_count_user_rooms(user_id) >= load_config().room.user_rooms_count


def _limit_text(lang: TranslationMainSchema) -> str:
    return format_html(lang.messages.rooms_menu.create_new_room.limit,
                       maximal_count_rooms=load_config().room.user_rooms_count)
