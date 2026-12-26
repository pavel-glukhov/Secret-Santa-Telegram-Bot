import logging

from aiogram import Router, types
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.formatting import format_html
from app.bot.filters.rooms import RoomAccess, room_action
from app.bot.keyboards.common import generate_inline_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.core.database.models import Room
from app.core.database.repo.rooms import RoomRepo
from app.services.room_pin import pins_are_enabled

logger = logging.getLogger(__name__)
router = Router()


@router.callback_query(room_action('config'), RoomAccess('owner'))
async def configuration_room(callback: types.CallbackQuery,
                             state: FSMContext,
                             session: AsyncSession,
                             lang: TranslationMainSchema,
                             room_number: int):
    await state.clear()
    room = await RoomRepo(session).get(room_number)
    await show_settings(callback, session, room, lang)


@router.callback_query(room_action('owner-plays'), RoomAccess('owner'))
async def toggle_owner_plays(callback: types.CallbackQuery,
                             session: AsyncSession,
                             lang: TranslationMainSchema,
                             room_number: int):
    """Until the draw the owner may take part in it or only organize the room."""
    rooms = RoomRepo(session)
    room = await rooms.get(room_number)
    if room.is_closed:
        return await show_settings(callback, session, room, lang)
    owner_plays = not room.owner_plays
    await rooms.update(room_number, owner_plays=owner_plays)
    logger.info(f'The owner of the room [{room_number}] '
                + ('takes part in the draw' if owner_plays else 'only organizes it'))
    texts = lang.messages.rooms_menu.settings_menu
    await show_settings(callback, session, await rooms.get(room_number), lang,
                        note=texts.owner_now_plays if owner_plays else texts.owner_now_organizes)


async def show_settings(callback: types.CallbackQuery, session: AsyncSession, room: Room,
                        lang: TranslationMainSchema, note: str | None = None) -> None:
    buttons = lang.buttons.room_menu.config_menu
    room_number = room.number
    keyboard = {
        buttons.room_change_name: f"room_change-name_{room_number}",
        buttons.room_change_budget: f"room_change-budget_{room_number}",
        buttons.room_change_delivery: f"room_change-delivery_{room_number}",
        buttons.room_exchange_date: f"room_exchange-date_{room_number}",
    }
    if not room.is_closed:
        keyboard[buttons.owner_plays_off if room.owner_plays
                 else buttons.owner_plays_on] = f"room_owner-plays_{room_number}"
        if room.has_pin or await pins_are_enabled(session):
            keyboard[buttons.room_pin] = f"room_pin_{room_number}"
    keyboard.update({
        buttons.room_change_owner: f"room_change-owner_{room_number}",
        buttons.room_delete: f"room_delete_{room_number}",
        lang.buttons.return_back_button: f"room_menu_{room_number}",
    })
    text = format_html(lang.messages.rooms_menu.settings_menu.main_menu,
                       room_name=room.name, room_number=room_number)
    if note:
        text += '\n\n' + note
    await callback.message.edit_text(text=text, reply_markup=generate_inline_keyboard(keyboard))
