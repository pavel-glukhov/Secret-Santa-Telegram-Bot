import logging

from aiogram import F, Router, types
from aiogram.filters import Command

from app.bot.formatting import format_html
from app.bot.keyborads.common import generate_inline_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.core.config.app_config import load_config

logger = logging.getLogger(__name__)
router = Router()


@router.callback_query(F.data == 'menu_about_game')
@router.message(Command(commands=['about']))
async def about_game(data: types.Message | types.CallbackQuery,
                     lang: TranslationMainSchema):
    message = data.message if isinstance(data, types.CallbackQuery) else data

    keyboard_inline = generate_inline_keyboard(
        {
            lang.buttons.return_back_button: "root_menu",
        }
    )
    message_text = format_html(lang.messages.main_menu.about_message,
        room_user_rooms_count=load_config().room.user_rooms_count,
        support_account=load_config().support_account
    )

    await message.edit_text(text=message_text, reply_markup=keyboard_inline)
