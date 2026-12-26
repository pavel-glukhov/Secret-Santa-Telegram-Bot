"""
CreateRoom flow: name -> budget -> delivery mode -> does the owner play -> the owner's wish -> the room.
An owner who only organizes is not asked for a wish.
"""
import logging

from aiogram import F, Router, types
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.formatting import format_html
from app.bot.keyboards.common import back_keyboard, cancel_keyboard, generate_inline_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.links import invitation_url
from app.bot.prompt import edit_prompt, start_prompt
from app.bot.states.rooms_states import CreateRoom
from app.bot.utils import prompt_text_too_long, safe_delete_message
from app.bot.validation import (ROOM_BUDGET_MAX_LENGTH, ROOM_NAME_MAX_LENGTH,
                                WISH_MAX_LENGTH)
from app.core.config.app_config import load_config
from app.core.database.models import DELIVERY_IN_PERSON, DELIVERY_MAIL, DELIVERY_MODES
from app.core.database.repo.rooms import RoomRepo

logger = logging.getLogger(__name__)
router = Router()

OWNER_PLAYS, OWNER_ORGANIZES = 'create_owner_plays', 'create_owner_organizes'


@router.callback_query(F.data == 'menu_create_new_room')
async def create_room(callback: types.CallbackQuery,
                      state: FSMContext,
                      session: AsyncSession,
                      lang: TranslationMainSchema,
                      event_from_user: types.User):
    if await limit_reached(session, event_from_user.id):
        return await callback.message.edit_text(text=limit_text(lang), reply_markup=back_keyboard(lang))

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
        return await edit_prompt(state, message, lang.messages.validation.long_room_name, cancel_keyboard(lang))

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
        return await edit_prompt(state, message, lang.messages.validation.long_budget, cancel_keyboard(lang))

    await state.update_data(room_budget=room_budget)
    await state.set_state(CreateRoom.waiting_for_delivery_mode)
    await edit_prompt(state, message, texts.choose_delivery, delivery_keyboard(lang, 'create_delivery'))


@router.callback_query(CreateRoom.waiting_for_delivery_mode, F.data.startswith('create_delivery_'))
async def process_delivery_mode(callback: types.CallbackQuery,
                                state: FSMContext,
                                lang: TranslationMainSchema):
    delivery_mode = callback.data.removeprefix('create_delivery_')
    if delivery_mode not in DELIVERY_MODES:
        return
    await state.update_data(delivery_mode=delivery_mode)
    await state.set_state(CreateRoom.waiting_for_owner_plays)
    await callback.message.edit_text(text=lang.messages.rooms_menu.create_new_room.choose_owner_plays,
                                     reply_markup=generate_inline_keyboard({
                                         lang.buttons.owner_plays_yes: OWNER_PLAYS,
                                         lang.buttons.owner_plays_no: OWNER_ORGANIZES,
                                         lang.buttons.cancel_button: 'cancel',
                                     }))


@router.callback_query(CreateRoom.waiting_for_owner_plays, F.data.in_({OWNER_PLAYS, OWNER_ORGANIZES}))
async def process_owner_plays(callback: types.CallbackQuery,
                              state: FSMContext,
                              session: AsyncSession,
                              lang: TranslationMainSchema):
    if callback.data == OWNER_ORGANIZES:
        await state.update_data(owner_plays=False)
        return await _create(callback.message, callback.from_user.id, state, session, lang, wish=None)
    await state.update_data(owner_plays=True)
    await state.set_state(CreateRoom.waiting_for_room_wishes)
    await callback.message.edit_text(text=lang.messages.rooms_menu.create_new_room.create_new_room_third_msg,
                                     reply_markup=cancel_keyboard(lang))


@router.message(CreateRoom.waiting_for_delivery_mode)
@router.message(CreateRoom.waiting_for_owner_plays)
async def text_instead_of_a_button(message: types.Message):
    """The answer is one of the buttons: anything typed is removed, the buttons stay."""
    await safe_delete_message(message, log_prefix="text_instead_of_a_button")


@router.message(CreateRoom.waiting_for_room_wishes, F.text)
async def process_wishes(message: types.Message,
                         state: FSMContext,
                         session: AsyncSession,
                         lang: TranslationMainSchema):
    wish = message.text
    await safe_delete_message(message, log_prefix="process_wishes")
    if len(wish) > WISH_MAX_LENGTH:
        return await prompt_text_too_long(state, message, lang, WISH_MAX_LENGTH)
    await _create(message, message.from_user.id, state, session, lang, wish=wish)


async def _create(message: types.Message,
                  owner_id: int,
                  state: FSMContext,
                  session: AsyncSession,
                  lang: TranslationMainSchema,
                  wish: str | None) -> None:
    """The room of the flow; message is the user's message or the prompt with the buttons."""
    if await limit_reached(session, owner_id):
        # the user may have received rooms (owner transfer) since the flow started
        await edit_prompt(state, message, limit_text(lang), back_keyboard(lang))
        return await state.clear()

    state_data = await state.get_data()
    room = await RoomRepo(session).create(user_wish=wish,
                                          owner_id=owner_id,
                                          name=state_data['room_name'],
                                          budget=state_data['room_budget'],
                                          # flows started before the mode existed
                                          delivery_mode=state_data.get('delivery_mode', DELIVERY_MAIL),
                                          owner_plays=state_data.get('owner_plays', True))
    logger.info(f'The new room "{room.number}" has been created by {owner_id}'
                + ('' if room.owner_plays else ', who only organizes it'))

    texts = lang.messages.rooms_menu.create_new_room
    await edit_prompt(state, message,
                      format_html(texts.create_new_room_forth_msg, room_name=room.name, room_number=room.number))
    await state.clear()

    await message.answer(text=f'{format_html(texts.join_room_url, url=invitation_url(room.number))}\n\n'
                              f'{lang.messages.rooms_menu.main.share_warning}')
    if not room.owner_plays:
        next_step = texts.create_new_room_additional_msg_organizer
    elif room.gifts_are_sent:
        next_step = texts.create_new_room_additional_msg
    else:
        next_step = texts.create_new_room_additional_msg_in_person
    await message.answer(
        text=next_step,
        reply_markup=generate_inline_keyboard({lang.buttons.menu: 'root_menu'}),
    )


def delivery_keyboard(lang: TranslationMainSchema, prefix: str) -> types.InlineKeyboardMarkup:
    """The two delivery modes as buttons with callback data '<prefix>_<mode>', then Cancel."""
    return generate_inline_keyboard({
        lang.buttons.delivery_mail: f'{prefix}_{DELIVERY_MAIL}',
        lang.buttons.delivery_in_person: f'{prefix}_{DELIVERY_IN_PERSON}',
        lang.buttons.cancel_button: 'cancel',
    })


async def limit_reached(session: AsyncSession, user_id: int) -> bool:
    return await RoomRepo(session).get_count_user_rooms(user_id) >= load_config().room.user_rooms_count


def limit_text(lang: TranslationMainSchema) -> str:
    return format_html(lang.messages.rooms_menu.create_new_room.limit,
                       maximal_count_rooms=load_config().room.user_rooms_count)
