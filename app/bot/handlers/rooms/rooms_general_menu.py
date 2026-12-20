import logging

from aiogram import Router, types
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.filters.rooms import RoomAccess, room_action
from app.bot.formatting import format_html
from app.bot.handlers.formatters import (delivery_mode_line, exchange_date_line, profile_information_formatter,
                                        recipient_name_line)
from app.bot.keyboards.common import back_keyboard, generate_inline_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.utils import to_user_timezone
from app.core.config.app_config import load_config
from app.core.database.models import Room
from app.core.database.repo.game_result import GameResultRepo
from app.core.database.repo.rooms import RoomRepo
from app.core.database.repo.users import UserRepo
from app.core.scheduler.operations import TaskScheduler

logger = logging.getLogger(__name__)
router = Router()


@router.callback_query(room_action('menu'), RoomAccess('member'))
async def my_room(callback: types.CallbackQuery,
                  session: AsyncSession,
                  lang: TranslationMainSchema,
                  room_number: int):
    await show_room_menu(callback, session, lang, room_number)


async def show_room_menu(callback: types.CallbackQuery,
                         session: AsyncSession,
                         lang: TranslationMainSchema,
                         room_number: int) -> None:
    """Room menu for the user who pressed the button: open or finished room."""
    user_id = callback.from_user.id
    room = await RoomRepo(session).get(room_number)

    if room.is_closed:
        text, keyboard = await closed_room_view(room, user_id, session, lang)
    else:
        text, keyboard = await _open_room_view(room, user_id, session, lang)
    await callback.message.edit_text(text=text, reply_markup=keyboard)


def invitation_url(room_number: int) -> str:
    return f'https://t.me/{load_config().bot.telegram_login}?start=room_{room_number}'


async def _open_room_view(room: Room,
                          user_id: int,
                          session: AsyncSession,
                          lang: TranslationMainSchema) -> tuple[str, types.InlineKeyboardMarkup]:
    buttons = lang.buttons.room_menu.user_room_buttons
    texts = lang.messages.rooms_menu.main
    is_owner = room.owner_id == user_id
    draw_task = TaskScheduler().get_task(room.number)

    text = format_html(texts.text_control_room,
                       room_name=room.name,
                       room_number=room.number,
                       room_budget=room.budget,
                       delivery_mode=delivery_mode_line(room, lang))
    if is_owner:
        text += format_html(texts.text_control_room_url, room_url=invitation_url(room.number))
    if draw_task:
        user = await UserRepo(session).get_user_or_none(user_id)
        draw_date = to_user_timezone(draw_task.next_run_time, user.timezone if user else None)
        text += format_html(texts.text_control_room_scheduler,
                            next_time_run=draw_date.strftime("%Y-%b-%d"))
    else:
        text += texts.text_control_room_not_scheduler
    if exchange := exchange_date_line(room, lang):
        text += f'\n{exchange}'

    keyboard = {}
    if is_owner:
        invite_text = lang.messages.rooms_menu.subscribe.invited_from_room_menu.format(
            room_url=invitation_url(room.number))
        keyboard.update({
            buttons.started_game if draw_task else buttons.start_game: f'room_start-game_{room.number}',
            buttons.room_member_list: f'room_member-list_{room.number}',
            buttons.invite_friend: {'is_invite': True, 'query': invite_text},
            buttons.configuration: f'room_config_{room.number}',
        })
    keyboard[buttons.room_show_wish] = f'room_show-wish_{room.number}'
    if not is_owner:
        keyboard[buttons.room_exit] = f'room_exit_{room.number}'
    keyboard[lang.buttons.return_back_button] = 'root_menu'
    return text, generate_inline_keyboard(keyboard)


async def closed_room_view(room: Room,
                            user_id: int,
                            session: AsyncSession,
                            lang: TranslationMainSchema) -> tuple[str, types.InlineKeyboardMarkup]:
    """A closed room either had a draw or was closed for lack of players."""
    buttons = lang.buttons.room_menu.user_room_buttons
    texts = lang.messages.rooms_menu.main
    results = GameResultRepo(session)

    if await results.get_room_id_count(room_id=room.number) <= 0:
        text = format_html(texts.room_closed_uns, room_number=room.number)
        keyboard = {}
        if room.owner_id == user_id:
            text += texts.room_closed_uns_for_own
            keyboard = {
                buttons.room_activate: f'room_activate_{room.number}',
                buttons.configuration: f'room_config_{room.number}',
            }
        keyboard[lang.buttons.return_back_button] = 'root_menu'
        return text, generate_inline_keyboard(keyboard)

    recipient = await results.get_recipient(room_id=room.number, user_id=user_id)
    if recipient is None:
        # A member the bot could not reach at the draw time took no part in it.
        text = format_html(texts.room_closed_not_participant, room_number=room.number)
        return text, back_keyboard(lang)

    recipient_information = (profile_information_formatter(recipient, lang) if room.gifts_are_sent
                             else recipient_name_line(recipient, lang))
    text = format_html(texts.room_closed_suc, user_information=recipient_information)
    if exchange := exchange_date_line(room, lang):
        text += f'\n\n{exchange}'
    return text, generate_inline_keyboard({
        buttons.room_closed_con_san: f'room_closed-con-san_{room.number}',
        buttons.room_closed_con_rec: f'room_closed-con-rec_{room.number}',
        lang.buttons.return_back_button: 'root_menu',
    })
