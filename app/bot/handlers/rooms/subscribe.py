"""
JoinRoom flow: by the room number (menu) or by an invitation link,
then the member's wish.
"""
import logging

from aiogram import F, Router, types
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.communication.group_cards import refresh_cards
from app.bot.communication.room_notices import tell_owner_about_member
from app.bot.filters.rooms import parse_room_number
from app.bot.formatting import format_html
from app.bot.keyboards.common import (back_keyboard, cancel_keyboard,
                                      create_common_keyboards,
                                      generate_inline_keyboard)
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.prompt import edit_prompt, start_prompt
from app.bot.states.rooms_states import JoinRoom
from app.bot.utils import prompt_text_too_long, safe_delete_message
from app.bot.validation import WISH_MAX_LENGTH
from app.bot.validation import parse_room_number as parse_room_number_text
from app.core.database.models import Room
from app.core.database.repo.rooms import RoomRepo
from app.core.database.repo.users import UserRepo

logger = logging.getLogger(__name__)
router = Router()


@router.callback_query(F.data.regexp(r"^inv_wlc_msg_\d+$"))
async def invitation_after_language(callback: types.CallbackQuery,
                                    session: AsyncSession,
                                    lang: TranslationMainSchema):
    """'Continue' after a new user chose the language on an invitation link."""
    room_number = parse_room_number(callback.data)
    await join_to_room_inv_welcome_message(callback, lang, session, room_number)


async def join_to_room_inv_welcome_message(event: types.Message | types.CallbackQuery,
                                           lang: TranslationMainSchema,
                                           session: AsyncSession,
                                           room_number: int | None) -> None:
    """The invitation to room_number with the "Enter" button."""
    room = await RoomRepo(session).get(room_number=room_number) if room_number else None
    texts = lang.messages.rooms_menu.subscribe
    if not _is_open(room):
        text, keyboard = texts.room_is_not_exist_or_closed_invitation, back_keyboard(lang)
    else:
        text = format_html(texts.room_invitation, room_name=room.name, room_id=room.number)
        keyboard = generate_inline_keyboard({lang.buttons.enter_to_joined_room: f'room_invite_{room.number}'})

    if isinstance(event, types.CallbackQuery):
        await event.message.edit_text(text=text, reply_markup=keyboard)
    else:
        await event.answer(text=text, reply_markup=keyboard)


@router.callback_query(F.data.regexp(r"^room_invite_\d+$"))
async def room_invitation(callback: types.CallbackQuery,
                          state: FSMContext,
                          lang: TranslationMainSchema,
                          session: AsyncSession,
                          event_from_user: types.User):
    """"Enter" under an invitation: ask for the wish."""
    room_number = parse_room_number(callback.data)
    room = await RoomRepo(session).get(room_number=room_number) if room_number else None
    texts = lang.messages.rooms_menu.subscribe

    if not _is_open(room):
        return await callback.message.edit_text(text=texts.room_is_not_exist_or_closed_invitation,
                                                reply_markup=back_keyboard(lang))
    if await RoomRepo(session).is_member(user_id=event_from_user.id, room_number=room.number):
        return await callback.message.edit_text(text=texts.already_joined,
                                                reply_markup=_to_room_keyboard(lang, room.number))

    prompt = await callback.message.edit_text(text=texts.subscribe_second_msg, reply_markup=cancel_keyboard(lang))
    await start_prompt(state, prompt)
    await state.update_data(room_number=room.number)
    await state.set_state(JoinRoom.waiting_for_wishes)


@router.callback_query(F.data == 'menu_join_room')
async def join_room(callback: types.CallbackQuery,
                    state: FSMContext,
                    lang: TranslationMainSchema):
    prompt = await callback.message.edit_text(text=lang.messages.rooms_menu.subscribe.subscribe_first_msg,
                                              reply_markup=cancel_keyboard(lang))
    await start_prompt(state, prompt)
    await state.set_state(JoinRoom.waiting_for_room_number)


@router.message(JoinRoom.waiting_for_room_number, F.text)
async def process_room_number(message: types.Message,
                              state: FSMContext,
                              session: AsyncSession,
                              lang: TranslationMainSchema):
    await safe_delete_message(message, log_prefix="process_room_number")
    texts = lang.messages.rooms_menu.subscribe
    user_id = message.from_user.id

    room_number = parse_room_number_text(message.text)
    if room_number is None:
        return await edit_prompt(state, message, texts.number_error, cancel_keyboard(lang))

    room = await RoomRepo(session).get(room_number=room_number)
    if not _is_open(room):
        logger.info(f'Incorrect room number [{room_number}] from [{user_id}]')
        return await edit_prompt(state, message, texts.room_is_not_exist_or_closed, cancel_keyboard(lang))

    if await RoomRepo(session).is_member(user_id=user_id, room_number=room_number):
        logger.info(f'The user [{user_id}] already is a member of the room [{room_number}]')
        await edit_prompt(state, message, texts.already_joined,
                          await create_common_keyboards(message, session, lang))
        return await state.clear()

    await state.update_data(room_number=room_number)
    await state.set_state(JoinRoom.waiting_for_wishes)
    await edit_prompt(state, message, texts.subscribe_second_msg, cancel_keyboard(lang))


@router.message(JoinRoom.waiting_for_wishes, F.text)
async def process_room_wishes(message: types.Message,
                              state: FSMContext,
                              session: AsyncSession,
                              lang: TranslationMainSchema):
    wish = message.text
    await safe_delete_message(message, log_prefix="process_room_wishes")
    if len(wish) > WISH_MAX_LENGTH:
        return await prompt_text_too_long(state, message, lang, WISH_MAX_LENGTH)

    user_id = message.from_user.id
    room_number = (await state.get_data())['room_number']
    texts = lang.messages.rooms_menu.subscribe

    room = await RoomRepo(session).get(room_number=room_number)
    # the room may have been deleted or the draw held since the number was entered
    if not _is_open(room) or not await RoomRepo(session).add_member(
            user_id=user_id, room_number=room_number, user_wish=wish):
        await edit_prompt(state, message, texts.room_is_not_exist_or_closed_invitation, back_keyboard(lang))
        return await state.clear()

    logger.info(f'The user [{user_id}] joined the room [{room_number}]')
    joined_text = texts.subscribe_third_msg if room.gifts_are_sent else texts.subscribe_third_msg_in_person
    await edit_prompt(state, message, format_html(joined_text, room_number=room_number),
                      _to_room_keyboard(lang, room_number))
    await state.clear()
    await tell_owner_about_member(session, room, await UserRepo(session).get_user_or_none(user_id), joined=True)
    await refresh_cards(room_number)


def _is_open(room: Room | None) -> bool:
    return room is not None and not room.is_closed


def _to_room_keyboard(lang: TranslationMainSchema, room_number: int) -> types.InlineKeyboardMarkup:
    return generate_inline_keyboard({lang.buttons.room_menu.subscribe.to_room: f"room_menu_{room_number}"})
