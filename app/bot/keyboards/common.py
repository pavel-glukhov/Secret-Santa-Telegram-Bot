from aiogram import types
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.filters.admin import is_admin
from app.bot.languages.schemes import TranslationMainSchema
from app.core import runtime
from app.core.config.app_config import load_config
from app.core.database.models import Room
from app.core.database.repo.rooms import RoomRepo
from app.core.scheduler.operations import TaskScheduler


async def create_common_keyboards(message: types.Message,
                                  session: AsyncSession,
                                  text: TranslationMainSchema) -> types.InlineKeyboardMarkup:
    """
    Generating main buttons
    :param message:
    :param session:
    :param text:
    :return:
    """
    # general buttons
    count_user_rooms = await RoomRepo(session).get_count_user_rooms(
        message.chat.id)
    keyboard_dict = {text.buttons.main_menu.join_room: "menu_join_room"}
    
    if count_user_rooms < load_config().room.user_rooms_count:
        keyboard_dict.update(
            {text.buttons.main_menu.create_room: "menu_create_new_room"}
        )
        
    user_id = message.chat.id
    user_rooms = await RoomRepo(session).get_all_users_of_room(user_id)

    if user_rooms:
        for room in user_rooms:
            is_owner = room.owner_id == user_id
            # add all users rooms' buttons
            keyboard_dict.update(
                {
                    personal_room_keyboard_formatter(
                        room, is_owner, text.formatter.your_room
                    ): f"room_menu_{room.number}"
                }
            )
    # general buttons that mast be in end of buttons list
    keyboard_dict[text.buttons.main_menu.user_profile] = "menu_user_profile"
    if runtime.webhook and await is_admin(session, user_id):
        # in polling mode nothing serves the panel
        keyboard_dict.update(admin_panel_button(text))
    keyboard_dict[text.buttons.main_menu.about] = "menu_about_game"
    keyboard_inline = generate_inline_keyboard(keyboard_dict)

    return keyboard_inline


def admin_panel_button(lang: TranslationMainSchema) -> dict:
    """The button that opens the admin panel (a Mini App), for generate_inline_keyboard."""
    url = f'https://{load_config().web.domain_name}/admin'
    return {lang.messages.admin.panel_button: {'web_app': types.WebAppInfo(url=url)}}


def personal_room_keyboard_formatter(
        room: Room, is_owner: bool, text_message: str) -> str:
    """
    Formatter of user's room buttons.
    Showing different message if user is owner of room.

    :param room:
    :param is_owner:
    :param text_message:
    :return:
    """
    owner_tag = ' 🤴' if is_owner else ''
    scheduler_tag = '⏱' if TaskScheduler().get_task(room.number) else ''
    closed_tag = '✅' if room.is_closed else ''
    
    return (f'{text_message}: {room.name} ({room.number})'
            f'{owner_tag} {scheduler_tag} {closed_tag}')


def generate_inline_keyboard(buttons: dict) -> types.InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for key, val in buttons.items():
        if isinstance(val, dict) and val.get("is_invite"):
            button = types.InlineKeyboardButton(
                text=key,
                switch_inline_query_chosen_chat=types.SwitchInlineQueryChosenChat(
                    query=val.get("query", ""),
                    allow_user_chats=True,
                    allow_group_chats=True
                )
            )
        else:
            params = val if isinstance(val, dict) else {"callback_data": val}
            button = types.InlineKeyboardButton(text=key, **params)

        builder.row(button)
    return builder.as_markup()


def cancel_keyboard(lang: TranslationMainSchema) -> types.InlineKeyboardMarkup:
    """The keyboard of a prompt waiting for input: only "Cancel"."""
    return generate_inline_keyboard({lang.buttons.cancel_button: 'cancel'})


def back_keyboard(lang: TranslationMainSchema, callback_data: str = 'root_menu') -> types.InlineKeyboardMarkup:
    """A single "Back" button leading to callback_data."""
    return generate_inline_keyboard({lang.buttons.return_back_button: callback_data})
