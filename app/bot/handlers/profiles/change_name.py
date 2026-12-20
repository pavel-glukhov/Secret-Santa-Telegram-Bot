import logging

from aiogram import F, Router, types
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.keyboards.common import back_keyboard, cancel_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.prompt import edit_prompt, start_flow
from app.bot.states.profiles_states import ChangeUserName
from app.bot.utils import prompt_text_too_long, safe_delete_message
from app.bot.validation import FIRST_NAME_MAX_LENGTH, LAST_NAME_MAX_LENGTH
from app.core.database.repo.users import UserRepo

logger = logging.getLogger(__name__)
router = Router()


@router.callback_query(F.data == 'profile_edit_name')
async def change_username(callback: types.CallbackQuery,
                          state: FSMContext,
                          lang: TranslationMainSchema):
    await start_flow(callback, state, ChangeUserName.waiting_for_first_name,
                     text=lang.messages.profile_menu.change_name.change_name_first_msg,
                     reply_markup=cancel_keyboard(lang))


@router.message(ChangeUserName.waiting_for_first_name, F.text)
async def process_changing_first_name(message: types.Message,
                                      state: FSMContext,
                                      lang: TranslationMainSchema):
    first_name = message.text.strip()
    await safe_delete_message(message, log_prefix="process_changing_first_name")
    texts = lang.messages.profile_menu.change_name

    if not first_name:
        return await edit_prompt(state, message, texts.change_name_first_msg, cancel_keyboard(lang))
    if len(first_name) > FIRST_NAME_MAX_LENGTH:
        return await prompt_text_too_long(state, message, lang, FIRST_NAME_MAX_LENGTH)

    await state.update_data(first_name=first_name)
    await edit_prompt(state, message, texts.change_name_second_msg, cancel_keyboard(lang))
    await state.set_state(ChangeUserName.waiting_for_last_name)


@router.message(ChangeUserName.waiting_for_last_name, F.text)
async def process_changing_last_name(message: types.Message,
                                     state: FSMContext,
                                     session: AsyncSession,
                                     lang: TranslationMainSchema):
    last_name = message.text.strip()
    await safe_delete_message(message, log_prefix="process_changing_last_name")
    texts = lang.messages.profile_menu.change_name

    if not last_name:
        return await edit_prompt(state, message, texts.change_name_second_msg, cancel_keyboard(lang))
    if len(last_name) > LAST_NAME_MAX_LENGTH:
        return await prompt_text_too_long(state, message, lang, LAST_NAME_MAX_LENGTH)

    user_id = message.from_user.id
    first_name = (await state.get_data()).get('first_name')
    await UserRepo(session).update_user(user_id, first_name=first_name, last_name=last_name)
    logger.info(f'The user [{user_id}] updated first and last name.')

    await edit_prompt(state, message, texts.change_name_third_msg, back_keyboard(lang, 'profile_edit'))
    await state.clear()
