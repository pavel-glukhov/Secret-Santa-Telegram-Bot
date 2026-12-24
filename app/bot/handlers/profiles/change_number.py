import logging
from datetime import datetime, timezone

from aiogram import F, Router, types
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.formatting import format_html
from app.bot.keyboards.common import back_keyboard, cancel_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.prompt import edit_prompt, start_flow
from app.bot.states.profiles_states import ChangePhoneNumber
from app.bot.utils import safe_delete_message
from app.bot.validation import parse_phone_number
from app.core.config.app_config import load_config
from app.core.database.repo.users import UserRepo
from app.core.encryption import CryptData

logger = logging.getLogger(__name__)
router = Router()


@router.callback_query(F.data == 'profile_edit_number')
async def change_phone_number(callback: types.CallbackQuery,
                              state: FSMContext,
                              lang: TranslationMainSchema):
    await start_flow(callback, state, ChangePhoneNumber.waiting_for_phone_number,
                     text=lang.messages.profile_menu.change_number.change_number_first_msg,
                     reply_markup=cancel_keyboard(lang))


@router.message(ChangePhoneNumber.waiting_for_phone_number, F.text)
async def process_changing_number(message: types.Message,
                                  state: FSMContext,
                                  session: AsyncSession,
                                  lang: TranslationMainSchema):
    phone_number = parse_phone_number(message.text)
    await safe_delete_message(message, log_prefix="process_changing_number")
    texts = lang.messages.profile_menu.change_number

    if phone_number is None:
        return await edit_prompt(state, message,
                                 format_html(texts.error, text=message.text),
                                 cancel_keyboard(lang))

    user_id = message.from_user.id
    encrypted = CryptData(key=load_config().encryption.key).encrypt(data=phone_number)
    await UserRepo(session).update_user(user_id, encrypted_number=encrypted,
                                        contacts_updated_at=datetime.now(timezone.utc))
    logger.info(f'The user [{user_id}] updated the phone number.')

    await edit_prompt(state, message, texts.change_number_second_msg, back_keyboard(lang, 'profile_edit'))
    await state.clear()
