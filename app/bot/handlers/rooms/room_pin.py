"""The PIN of a room (owner): set, change or remove it. Setting one is possible when an administrator allowed it."""
import logging

from aiogram import F, Router, types
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.communication.group_cards import refresh_cards
from app.bot.filters.rooms import RoomAccess, room_action
from app.bot.formatting import format_html
from app.bot.handlers.rooms.settings_menu import show_settings
from app.bot.keyboards.common import back_keyboard, cancel_keyboard, generate_inline_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.links import invitation_url
from app.bot.prompt import edit_prompt, start_flow
from app.bot.states.rooms_states import SetRoomPin
from app.bot.utils import safe_delete_message
from app.bot.validation import parse_pin
from app.core.database.repo.rooms import RoomRepo
from app.services.room_pin import pin_of, pins_are_enabled, remove_pin, set_pin

logger = logging.getLogger(__name__)
router = Router()


@router.callback_query(room_action('pin'), RoomAccess('owner'))
async def room_pin(callback: types.CallbackQuery,
                   state: FSMContext,
                   session: AsyncSession,
                   lang: TranslationMainSchema,
                   room_number: int):
    room = await RoomRepo(session).get(room_number)
    if room.is_closed or not room.has_pin:
        return await change_pin(callback, state, session, lang, room_number)
    buttons = lang.buttons.room_menu.config_menu
    keyboard = {}
    if await pins_are_enabled(session):
        keyboard[buttons.pin_change] = f'room_pin-change_{room_number}'
    keyboard[buttons.pin_remove] = f'room_pin-remove_{room_number}'
    keyboard[lang.buttons.return_back_button] = f'room_config_{room_number}'
    await callback.message.edit_text(
        text=format_html(lang.messages.rooms_menu.room_pin.current, pin=pin_of(room) or '—'),
        reply_markup=generate_inline_keyboard(keyboard))


@router.callback_query(room_action('pin-change'), RoomAccess('owner'))
async def change_pin(callback: types.CallbackQuery,
                     state: FSMContext,
                     session: AsyncSession,
                     lang: TranslationMainSchema,
                     room_number: int):
    room = await RoomRepo(session).get(room_number)
    if room.is_closed or not await pins_are_enabled(session):
        return await show_settings(callback, session, room, lang)
    await start_flow(callback, state, SetRoomPin.waiting_for_pin, lang.messages.rooms_menu.room_pin.ask,
                     cancel_keyboard(lang), room_number=room_number)


@router.message(SetRoomPin.waiting_for_pin, F.text, RoomAccess('owner'))
async def process_new_pin(message: types.Message,
                          state: FSMContext,
                          session: AsyncSession,
                          lang: TranslationMainSchema):
    await safe_delete_message(message, log_prefix='process_new_pin')
    texts = lang.messages.rooms_menu.room_pin
    room_number = (await state.get_data())['room_number']
    back = back_keyboard(lang, f'room_config_{room_number}')
    if not await pins_are_enabled(session):
        # switched off by the administrator in the meantime
        await edit_prompt(state, message, texts.disabled, back)
        return await state.clear()

    pin = parse_pin(message.text)
    if pin is None:
        return await edit_prompt(state, message, texts.format_error, cancel_keyboard(lang))

    await set_pin(session, room_number, pin)
    room = await RoomRepo(session).get(room_number)
    done = format_html(texts.done, pin=pin, room_url=invitation_url(room_number, room.join_key))
    await edit_prompt(state, message, f'{done}\n\n{lang.messages.rooms_menu.main.share_warning}', back)
    await state.clear()
    # the button of the cards leads to the new link
    await refresh_cards(room_number)


@router.callback_query(room_action('pin-remove'), RoomAccess('owner'))
async def delete_pin(callback: types.CallbackQuery,
                     session: AsyncSession,
                     lang: TranslationMainSchema,
                     room_number: int):
    room = await RoomRepo(session).get(room_number)
    removed = room.has_pin
    if removed:
        await remove_pin(session, room_number)
    await show_settings(callback, session, await RoomRepo(session).get(room_number), lang,
                        note=lang.messages.rooms_menu.room_pin.removed if removed else None)
    if removed:
        await refresh_cards(room_number)
