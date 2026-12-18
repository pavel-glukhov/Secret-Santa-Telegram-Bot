import logging
import re

from aiogram import F, Router, types
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.handlers.rooms.subscribe import join_to_room_inv_welcome_message
from app.bot.handlers.start.language import select_language
from app.bot.keyborads.common import create_common_keyboards
from app.bot.languages.loader import resolve_language
from app.bot.languages.schemes import TranslationMainSchema
from app.core.database.models import User
from app.core.database.repo.users import UserRepo

logger = logging.getLogger(__name__)
router = Router()


@router.callback_query(F.data == "cancel")
async def cancel_handler(callback: types.CallbackQuery,
                         state: FSMContext,
                         session: AsyncSession,
                         lang: TranslationMainSchema):
    await state.clear()
    await root_menu(callback.message, session, lang)


@router.callback_query(F.data == 'start_menu')
async def start_menu(callback: types.CallbackQuery,
                     state: FSMContext,
                     session: AsyncSession,
                     lang: TranslationMainSchema):
    """
    'Menu' button under notifications (draw results, etc.).
    Opens the menu in a new message so the notification itself is kept.
    """
    await state.clear()
    await callback.answer()
    await root_menu(callback, session=session, lang=lang, edit_message=False)


@router.message(Command(commands=["start"]))
async def start(message: types.Message, state: FSMContext,
                session: AsyncSession,
                lang: TranslationMainSchema,
                available_languages: list):
    await state.clear()
    _, is_new_user = await create_user_or_enable(message, session, _language_code(message))
    payload_data = check_payload(message)

    if is_new_user:
        # A new user chooses the language first. Until then the language
        # detected from Telegram is used; the invitation (if any) follows
        # the selection.
        await select_language(message, available_languages, **(payload_data or {}))
        return None

    if payload_data:
        await join_to_room_inv_welcome_message(message, lang, session, payload_data['room_id'])
        return None

    await message.answer(text=lang.messages.main_menu.start_message)
    await root_menu(message, session=session, lang=lang, edit_message=False)


INVITATION_PAYLOAD_RE = re.compile(r'room_(\d+)')


def check_payload(message):
    """Checking of payload data if user went to the bot via invitation url"""
    parts = message.text.split(" ", maxsplit=1)
    if len(parts) == 2:
        match = INVITATION_PAYLOAD_RE.fullmatch(parts[1].strip())
        if match:
            return {'room_id': int(match.group(1))}
    return None


@router.callback_query(F.data == 'root_menu')
async def root_menu(data: types.Message | types.CallbackQuery,
                    session: AsyncSession,
                    lang: TranslationMainSchema,
                    edit_message=True):
    message = data.message if isinstance(data, types.CallbackQuery) else data

    user, _ = await create_user_or_enable(message, session, _language_code(data))
    keyboard = await create_common_keyboards(message, session, lang)
    is_profile_filled = bool(user.encrypted_address and user.encrypted_number)

    text_reminder_notification_for_user = lang.messages.main_menu.menu_reminder
    text_menu_message = lang.messages.main_menu.menu

    message_text = (
        text_menu_message if is_profile_filled
        else text_reminder_notification_for_user + text_menu_message
    )

    send = message.edit_text if edit_message else message.answer
    await send(text=message_text, reply_markup=keyboard)


def _language_code(event: types.Message | types.CallbackQuery) -> str | None:
    """Telegram language_code of the user who triggered the event (never the bot)."""
    from_user = event.from_user
    if from_user is None or from_user.is_bot:
        return None
    return from_user.language_code


async def create_user_or_enable(message: types.Message,
                                session: AsyncSession,
                                language_code: str | None = None) -> tuple[User, bool]:
    """
    :param language_code: Telegram language_code of the user, used to pick
        the bot language for users who have not chosen one yet.
    :return: the user and whether it has just been created
    """
    language = resolve_language(language_code)
    user_repo = UserRepo(session)
    user, created = await user_repo.get_or_create(
        user_id=message.chat.id,
        username=message.chat.username,
        first_name=message.chat.first_name,
        last_name=message.chat.last_name,
        language=language,
    )
    if created:
        logger.info(f'The new user [ID:{message.chat.id}] has been created')
    elif not user.language:
        await user_repo.update_user(message.chat.id, language=language)
        user.language = language

    if not user.is_active:
        await user_repo.enable_user(message.chat.id)
        logger.info(f'The user [ID:{message.chat.id}] has been enabled')
    return user, created
