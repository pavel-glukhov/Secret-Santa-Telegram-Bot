import logging

from aiogram import F, Router, types
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.filters.rooms import RoomAccess, room_action
from app.bot.formatting import format_html
from app.bot.handlers.rooms.rooms_general_menu import show_room_menu
from app.bot.keyboards.common import back_keyboard, cancel_keyboard, generate_inline_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.prompt import edit_prompt, start_flow
from app.bot.states.wishes_states import ChangeWish
from app.bot.utils import prompt_text_too_long, safe_delete_message
from app.bot.validation import WISH_MAX_LENGTH
from app.bot.views.rooms import closed_room_view
from app.core.database.repo.rooms import RoomRepo
from app.core.database.repo.wishes import WishRepo

logger = logging.getLogger(__name__)
router = Router()


@router.callback_query(room_action('show-wish'), RoomAccess('member'))
async def show_wishes(callback: types.CallbackQuery,
                      session: AsyncSession,
                      lang: TranslationMainSchema,
                      room_number: int):
    room = await RoomRepo(session).get(room_number)
    wish = await WishRepo(session).get(callback.from_user.id, room_number)

    keyboard = {}
    if not room.is_closed:  # after the draw the wish has already been sent to the Santa
        keyboard[lang.buttons.wishes_menu.change_wish] = f'room_change-wish_{room_number}'
    keyboard[lang.buttons.return_back_button] = f'room_menu_{room_number}'

    await callback.message.edit_text(
        text=format_html(lang.messages.wishes_menu.your_wishes,
                         wishes=wish or lang.formatter.wish_is_not_specified),
        reply_markup=generate_inline_keyboard(keyboard),
    )


@router.callback_query(room_action('change-wish'), RoomAccess('member'))
async def update_wishes(callback: types.CallbackQuery,
                        state: FSMContext,
                        session: AsyncSession,
                        lang: TranslationMainSchema,
                        room_number: int):
    if (await RoomRepo(session).get(room_number)).is_closed:
        await show_room_menu(callback, session, lang, room_number)
        return

    await start_flow(callback, state, ChangeWish.waiting_for_wishes,
                     text=lang.messages.wishes_menu.new_wishes,
                     reply_markup=cancel_keyboard(lang),
                     room_number=room_number)


@router.message(ChangeWish.waiting_for_wishes, F.text, RoomAccess('member'))
async def process_updating_wishes(message: types.Message,
                                  state: FSMContext,
                                  session: AsyncSession,
                                  lang: TranslationMainSchema):
    wish = message.text.strip()
    await safe_delete_message(message, log_prefix="process_updating_wishes")

    if not wish:
        return await edit_prompt(state, message, lang.messages.wishes_menu.new_wishes, cancel_keyboard(lang))
    if len(wish) > WISH_MAX_LENGTH:
        return await prompt_text_too_long(state, message, lang, WISH_MAX_LENGTH)

    user_id = message.from_user.id
    room_number = (await state.get_data())['room_number']
    room = await RoomRepo(session).get(room_number)

    if room.is_closed:
        # the draw took place while the wish was being typed: it used the old one
        text, keyboard = await closed_room_view(room, user_id, session, lang)
        await edit_prompt(state, message, text, keyboard)
        await state.clear()
        return

    await WishRepo(session).create_or_update_wish_for_room(wish=wish, user_id=user_id, room_number=room_number)
    logger.info(f'The user [{user_id}] changed the wishes in the room [{room_number}]')
    await edit_prompt(state, message,
                      format_html(lang.messages.wishes_menu.changed_wishes, room_name=room.name, wish=wish),
                      back_keyboard(lang, f'room_menu_{room_number}'))
    await state.clear()
