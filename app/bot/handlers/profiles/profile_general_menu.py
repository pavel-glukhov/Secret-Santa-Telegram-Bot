import logging

from aiogram import F, Router, types
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.formatting import format_html
from app.bot.handlers.formatters import profile_information_formatter
from app.bot.keyboards.common import generate_inline_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.core.database.repo.users import UserRepo

logger = logging.getLogger(__name__)
router = Router()


@router.callback_query(F.data == 'menu_user_profile')
async def my_profile(callback: types.CallbackQuery,
                     state: FSMContext,
                     session: AsyncSession,
                     lang: TranslationMainSchema):
    await state.clear()  # a menu ends any unfinished profile flow
    user = await UserRepo(session).get_user_or_none(callback.from_user.id)
    await callback.message.edit_text(
        text=format_html(lang.messages.profile_menu.main_menu.menu_message,
                         user_information=profile_information_formatter(user, lang)),
        reply_markup=generate_inline_keyboard({
            lang.buttons.profile_menu.change_profile: 'profile_edit',
            lang.buttons.return_back_button: 'root_menu',
        }),
    )


@router.callback_query(F.data == 'profile_edit')
async def edit_profile(callback: types.CallbackQuery,
                       state: FSMContext,
                       lang: TranslationMainSchema):
    await state.clear()  # a menu ends any unfinished profile flow
    buttons = lang.buttons.profile_menu
    await callback.message.edit_text(
        text=lang.messages.profile_menu.main_menu.profile_edit_message,
        reply_markup=generate_inline_keyboard({
            buttons.profile_edit_name: 'profile_edit_name',
            buttons.profile_edit_address: 'profile_edit_address',
            buttons.profile_edit_number: 'profile_edit_number',
            buttons.change_time_zone: 'change_time_zone',
            buttons.change_language: 'profile_language',
            buttons.profile_edit_delete_all: 'profile_edit_delete_all',
            lang.buttons.return_back_button: 'menu_user_profile',
        }),
    )
