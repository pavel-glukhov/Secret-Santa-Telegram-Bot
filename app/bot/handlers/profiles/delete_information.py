import logging

from aiogram import F, Router, types
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.keyboards.common import back_keyboard, generate_inline_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.states.profiles_states import DeleteUserInformation
from app.core.database.repo.users import UserRepo

logger = logging.getLogger(__name__)
router = Router()

PERSONAL_DATA = ('first_name', 'last_name', 'email', 'encrypted_address', 'encrypted_number')


@router.callback_query(F.data == 'profile_edit_delete_all')
async def delete_user_information(callback: types.CallbackQuery,
                                  state: FSMContext,
                                  lang: TranslationMainSchema):
    await callback.message.edit_text(
        text=lang.messages.profile_menu.delete_information.delete_information_first_msg,
        reply_markup=generate_inline_keyboard({
            lang.buttons.confirm_button: 'confirm_deletion',
            lang.buttons.cancel_button: 'cancel_deletion',
        }),
    )
    await state.set_state(DeleteUserInformation.waiting_for_conformation)


@router.callback_query(F.data == 'confirm_deletion', DeleteUserInformation.waiting_for_conformation)
async def process_deleting_information(callback: types.CallbackQuery,
                                       state: FSMContext,
                                       session: AsyncSession,
                                       lang: TranslationMainSchema):
    user_id = callback.from_user.id
    await UserRepo(session).update_user(user_id=user_id, **dict.fromkeys(PERSONAL_DATA))
    logger.info(f'The user [{user_id}] deleted personal information.')

    await state.clear()
    await callback.message.edit_text(
        text=lang.messages.profile_menu.delete_information.delete_information_second_msg,
        reply_markup=back_keyboard(lang, 'menu_user_profile'),
    )


@router.callback_query(F.data == 'cancel_deletion', DeleteUserInformation.waiting_for_conformation)
async def cancel_deleting_information(callback: types.CallbackQuery,
                                      state: FSMContext,
                                      lang: TranslationMainSchema):
    await state.clear()
    await callback.message.edit_text(
        text=lang.messages.profile_menu.delete_information.cancel_message,
        reply_markup=back_keyboard(lang, 'menu_user_profile'),
    )
