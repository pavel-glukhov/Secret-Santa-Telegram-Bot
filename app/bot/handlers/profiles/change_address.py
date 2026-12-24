import logging
from datetime import datetime, timezone

from aiogram import F, Router, types
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.keyboards.common import back_keyboard, cancel_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.prompt import edit_prompt, start_flow
from app.bot.states.profiles_states import ChangeAddress
from app.bot.utils import safe_delete_message
from app.bot.validation import ADDRESS_MAX_LENGTH
from app.core.config.app_config import load_config
from app.core.database.repo.users import UserRepo
from app.core.encryption import CryptData

logger = logging.getLogger(__name__)
router = Router()


@router.callback_query(F.data == 'profile_edit_address')
async def change_user_address(callback: types.CallbackQuery,
                              state: FSMContext,
                              lang: TranslationMainSchema):
    await start_flow(callback, state, ChangeAddress.waiting_for_address_information,
                     text=lang.messages.profile_menu.change_address.change_address_first_msg,
                     reply_markup=cancel_keyboard(lang))


@router.message(ChangeAddress.waiting_for_address_information, F.text)
async def process_changing_address(message: types.Message,
                                   state: FSMContext,
                                   session: AsyncSession,
                                   lang: TranslationMainSchema):
    address = message.text.strip()
    await safe_delete_message(message, log_prefix="process_changing_address")
    texts = lang.messages.profile_menu.change_address

    if not address:
        return await edit_prompt(state, message, texts.change_address_first_msg, cancel_keyboard(lang))
    if len(address) > ADDRESS_MAX_LENGTH:
        return await edit_prompt(state, message, texts.error, cancel_keyboard(lang))

    user_id = message.from_user.id
    encrypted = CryptData(key=load_config().encryption.key).encrypt(data=address)
    await UserRepo(session).update_user(user_id, encrypted_address=encrypted,
                                        contacts_updated_at=datetime.now(timezone.utc))
    logger.info(f'The user [{user_id}] updated an address.')

    await edit_prompt(state, message, texts.change_address_second_msg, back_keyboard(lang, 'profile_edit'))
    await state.clear()
