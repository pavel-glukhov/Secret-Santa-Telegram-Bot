"""
JoinRoom flow: by the room number (menu) or by an invitation link, the PIN if
the room has one and the link does not carry its key, then the member's wish.

Every way in goes through _find_room: a number nobody has is a guess, and
guesses are limited (app.services.join_attempts).
"""
import logging

from aiogram import F, Router, types
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.communication.group_cards import refresh_cards
from app.bot.communication.room_notices import tell_owner_about_member
from app.bot.formatting import format_html
from app.bot.keyboards.common import (back_keyboard, cancel_keyboard,
                                      create_common_keyboards,
                                      generate_inline_keyboard)
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.links import INVITATION, invitation, parse_invitation
from app.bot.prompt import edit_prompt, start_flow
from app.bot.states.rooms_states import JoinRoom
from app.bot.utils import prompt_text_too_long, safe_delete_message
from app.bot.validation import WISH_MAX_LENGTH, parse_pin, parse_room_number
from app.core.database.models import Room
from app.core.database.repo.rooms import RoomRepo
from app.core.database.repo.users import UserRepo
from app.services.join_attempts import JoinAttempts
from app.services.room_pin import is_pin_of, may_enter

logger = logging.getLogger(__name__)
router = Router()


@router.callback_query(F.data.regexp(rf"^inv_wlc_msg_{INVITATION}$"))
async def invitation_after_language(callback: types.CallbackQuery,
                                    session: AsyncSession,
                                    lang: TranslationMainSchema,
                                    event_from_user: types.User):
    """'Continue' after a new user chose the language on an invitation link."""
    room_number, key = parse_invitation(callback.data)
    await join_to_room_inv_welcome_message(callback, lang, session, room_number, key, event_from_user.id)


async def join_to_room_inv_welcome_message(event: types.Message | types.CallbackQuery,
                                           lang: TranslationMainSchema,
                                           session: AsyncSession,
                                           room_number: int | None,
                                           key: str | None,
                                           user_id: int) -> None:
    """The invitation to room_number with the "Enter" button."""
    room, minutes = await _find_room(session, user_id, room_number, key)
    texts = lang.messages.rooms_menu.subscribe
    if minutes:
        text, keyboard = format_html(texts.too_many_attempts, minutes=minutes), back_keyboard(lang)
    elif not _is_open(room):
        text, keyboard = texts.room_is_not_exist_or_closed_invitation, back_keyboard(lang)
    else:
        if may_enter(room, key):
            text = format_html(texts.room_invitation, room_name=room.name, room_id=room.number)
        else:
            # nothing about the room to those who may have guessed the number
            text = format_html(texts.room_invitation_pin, room_id=room.number)
        keyboard = generate_inline_keyboard(
            {lang.buttons.enter_to_joined_room: f'room_invite_{invitation(room.number, key)}'})

    if isinstance(event, types.CallbackQuery):
        await event.message.edit_text(text=text, reply_markup=keyboard)
    else:
        await event.answer(text=text, reply_markup=keyboard)


@router.callback_query(F.data.regexp(rf"^room_invite_{INVITATION}$"))
async def room_invitation(callback: types.CallbackQuery,
                          state: FSMContext,
                          lang: TranslationMainSchema,
                          session: AsyncSession,
                          event_from_user: types.User):
    """"Enter" under an invitation: ask for the PIN, if it is needed, and for the wish."""
    room_number, key = parse_invitation(callback.data)
    room, minutes = await _find_room(session, event_from_user.id, room_number, key)
    texts = lang.messages.rooms_menu.subscribe

    if minutes:
        return await callback.message.edit_text(text=format_html(texts.too_many_attempts, minutes=minutes),
                                                reply_markup=back_keyboard(lang))
    if not _is_open(room):
        return await callback.message.edit_text(text=texts.room_is_not_exist_or_closed_invitation,
                                                reply_markup=back_keyboard(lang))
    if await RoomRepo(session).is_member(user_id=event_from_user.id, room_number=room.number):
        return await callback.message.edit_text(text=texts.already_joined,
                                                reply_markup=_to_room_keyboard(lang, room.number))

    if may_enter(room, key):
        next_state, text = JoinRoom.waiting_for_wishes, texts.subscribe_second_msg
    else:
        next_state, text = JoinRoom.waiting_for_pin, format_html(texts.pin_ask, room_number=room.number)
    await start_flow(callback, state, next_state, text, cancel_keyboard(lang), room_number=room.number, room_key=key)


@router.callback_query(F.data == 'menu_join_room')
async def join_room(callback: types.CallbackQuery,
                    state: FSMContext,
                    session: AsyncSession,
                    lang: TranslationMainSchema,
                    event_from_user: types.User):
    texts = lang.messages.rooms_menu.subscribe
    if minutes := await JoinAttempts(session, event_from_user.id).pause_left():
        return await callback.message.edit_text(text=format_html(texts.too_many_attempts, minutes=minutes),
                                                reply_markup=back_keyboard(lang))
    await start_flow(callback, state, JoinRoom.waiting_for_room_number, texts.subscribe_first_msg,
                     cancel_keyboard(lang))


@router.message(JoinRoom.waiting_for_room_number, F.text)
async def process_room_number(message: types.Message,
                              state: FSMContext,
                              session: AsyncSession,
                              lang: TranslationMainSchema):
    await safe_delete_message(message, log_prefix="process_room_number")
    texts = lang.messages.rooms_menu.subscribe
    user_id = message.from_user.id

    room_number = parse_room_number(message.text)
    if room_number is None:
        return await edit_prompt(state, message, texts.number_error, cancel_keyboard(lang))

    room, minutes = await _find_room(session, user_id, room_number)
    if minutes:
        return await _stop_guessing(state, message, lang, minutes)
    if not _is_open(room):
        logger.info(f'Incorrect room number [{room_number}] from [{user_id}]')
        return await edit_prompt(state, message, texts.room_is_not_exist_or_closed, cancel_keyboard(lang))

    if await RoomRepo(session).is_member(user_id=user_id, room_number=room_number):
        logger.info(f'The user [{user_id}] already is a member of the room [{room_number}]')
        await edit_prompt(state, message, texts.already_joined,
                          await create_common_keyboards(message, session, lang))
        return await state.clear()

    await state.update_data(room_number=room_number, room_key=None)
    if room.has_pin:
        return await _ask_pin(state, message, lang, room)
    await _ask_wish(state, message, lang)


@router.message(JoinRoom.waiting_for_pin, F.text)
async def process_room_pin(message: types.Message,
                           state: FSMContext,
                           session: AsyncSession,
                           lang: TranslationMainSchema):
    await safe_delete_message(message, log_prefix="process_room_pin")
    texts = lang.messages.rooms_menu.subscribe
    user_id = message.from_user.id
    pin = parse_pin(message.text)
    if pin is None:
        return await edit_prompt(state, message, lang.messages.rooms_menu.room_pin.format_error, cancel_keyboard(lang))

    room_number = (await state.get_data()).get('room_number')
    if room_number is None:
        # several messages sent at once: the one before has ended the flow
        return
    room = await RoomRepo(session).get(room_number=room_number)
    if not _is_open(room):
        await edit_prompt(state, message, texts.room_is_not_exist_or_closed_invitation, back_keyboard(lang))
        return await state.clear()

    if room.has_pin:
        attempts = JoinAttempts(session, user_id)
        if not await attempts.take():
            return await _stop_guessing(state, message, lang, await attempts.pause_left())
        if not is_pin_of(room, pin):
            logger.info(f'Wrong PIN of the room [{room.number}] from [{user_id}]')
            if left := await attempts.left():
                return await edit_prompt(state, message, format_html(texts.pin_wrong, left=left), cancel_keyboard(lang))
            return await _stop_guessing(state, message, lang, await attempts.pause_left())
        await attempts.give_back()
    await state.update_data(room_key=room.join_key)
    await _ask_wish(state, message, lang)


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
    data = await state.get_data()
    room_number = data.get('room_number')
    if room_number is None:
        return
    texts = lang.messages.rooms_menu.subscribe

    room = await RoomRepo(session).get(room_number=room_number)
    if _is_open(room) and not may_enter(room, data.get('room_key')):
        # the owner has set or changed the PIN in the meantime
        return await _ask_pin(state, message, lang, room)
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


async def _find_room(session: AsyncSession, user_id: int, room_number: int | None,
                     key: str | None = None) -> tuple[Room | None, int]:
    """
    The room, or None and the minutes of the pause of a user who guesses too
    much. The link of a room with a PIN always works: its key is not a guess.
    """
    if room_number is None:
        return None, 0
    room = await RoomRepo(session).get(room_number=room_number)
    if room is not None and room.has_pin and may_enter(room, key):
        return room, 0
    attempts = JoinAttempts(session, user_id)
    if not await attempts.take():
        return None, await attempts.pause_left()
    if room is None:
        return None, await attempts.pause_left()
    await attempts.give_back()
    return room, 0


async def _ask_pin(state: FSMContext, message: types.Message, lang: TranslationMainSchema, room: Room) -> None:
    await state.set_state(JoinRoom.waiting_for_pin)
    await edit_prompt(state, message,
                      format_html(lang.messages.rooms_menu.subscribe.pin_ask, room_number=room.number),
                      cancel_keyboard(lang))


async def _ask_wish(state: FSMContext, message: types.Message, lang: TranslationMainSchema) -> None:
    await state.set_state(JoinRoom.waiting_for_wishes)
    await edit_prompt(state, message, lang.messages.rooms_menu.subscribe.subscribe_second_msg, cancel_keyboard(lang))


async def _stop_guessing(state: FSMContext, message: types.Message, lang: TranslationMainSchema, minutes: int) -> None:
    await edit_prompt(state, message,
                      format_html(lang.messages.rooms_menu.subscribe.too_many_attempts, minutes=minutes),
                      back_keyboard(lang))
    await state.clear()


def _is_open(room: Room | None) -> bool:
    return room is not None and not room.is_closed


def _to_room_keyboard(lang: TranslationMainSchema, room_number: int) -> types.InlineKeyboardMarkup:
    return generate_inline_keyboard({lang.buttons.room_menu.subscribe.to_room: f"room_menu_{room_number}"})
