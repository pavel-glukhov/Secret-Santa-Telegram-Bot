"""Entry points: /start (with an optional invitation), the main menu, cancel."""
import logging
import re

from aiogram import F, Router, types
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.handlers.rooms.subscribe import join_to_room_inv_welcome_message
from app.bot.handlers.start.language import send_language_selection
from app.bot.keyboards.common import create_common_keyboards
from app.bot.languages.loader import resolve_language
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.links import INVITATION, invitation, parse_invitation
from app.core.database.models import User
from app.core.database.repo.rooms import RoomRepo
from app.core.database.repo.users import UserRepo

logger = logging.getLogger(__name__)
router = Router()

INVITATION_PAYLOAD_RE = re.compile(rf'room_{INVITATION}')


@router.message(CommandStart())
async def start(message: types.Message,
                state: FSMContext,
                session: AsyncSession,
                lang: TranslationMainSchema,
                available_languages: list[str],
                event_from_user: types.User):
    await state.clear()
    _, is_new_user = await create_user_or_enable(event_from_user, session)
    room_number, key = check_payload(message)

    if is_new_user:
        # A new user chooses the language first (until then the language
        # detected from Telegram is used); the invitation follows the choice.
        await send_language_selection(message, available_languages,
                                      invitation=invitation(room_number, key) if room_number else None)
    elif room_number:
        await join_to_room_inv_welcome_message(message, lang, session, room_number, key, event_from_user.id)
    else:
        await message.answer(text=lang.messages.main_menu.start_message)
        await show_main_menu(message, event_from_user, session, lang, edit=False)


@router.callback_query(F.data == 'root_menu')
async def root_menu(callback: types.CallbackQuery,
                    state: FSMContext,
                    session: AsyncSession,
                    lang: TranslationMainSchema,
                    event_from_user: types.User):
    await state.clear()
    await show_main_menu(callback.message, event_from_user, session, lang, edit=True)


@router.callback_query(F.data == "cancel")
async def cancel_handler(callback: types.CallbackQuery,
                         state: FSMContext,
                         session: AsyncSession,
                         lang: TranslationMainSchema,
                         event_from_user: types.User):
    await state.clear()
    await show_main_menu(callback.message, event_from_user, session, lang, edit=True)


@router.callback_query(F.data == 'start_menu')
async def start_menu(callback: types.CallbackQuery,
                     state: FSMContext,
                     session: AsyncSession,
                     lang: TranslationMainSchema,
                     event_from_user: types.User):
    """
    'Menu' button under notifications (draw results, etc.).
    Opens the menu in a new message so the notification itself is kept.
    """
    await state.clear()
    await show_main_menu(callback.message, event_from_user, session, lang, edit=False)


def check_payload(message: types.Message) -> tuple[int | None, str | None]:
    """The room number and the key of an invitation link: /start room_<number>[_<key>]."""
    parts = (message.text or '').split(" ", maxsplit=1)
    if len(parts) == 2:
        payload = parts[1].strip()
        if INVITATION_PAYLOAD_RE.fullmatch(payload):
            return parse_invitation(payload)
    return None, None


async def show_main_menu(message: types.Message,
                         tg_user: types.User,
                         session: AsyncSession,
                         lang: TranslationMainSchema,
                         edit: bool) -> None:
    """
    The main menu in the chat of message: the bot's own message is edited
    (edit=True) or a new message is sent.
    """
    user, _ = await create_user_or_enable(tg_user, session)
    keyboard = await create_common_keyboards(message, session, lang)

    menu = lang.messages.main_menu
    text = menu.menu_reminder + menu.menu if await _needs_contacts(user, session) else menu.menu

    send = message.edit_text if edit else message.answer
    await send(text=text, reply_markup=keyboard)


async def _needs_contacts(user: User, session: AsyncSession) -> bool:
    """
    The address or the phone is missing and may be needed: the user has no
    open room yet, or one of the open rooms sends the gifts by post.
    """
    if user.encrypted_address and user.encrypted_number:
        return False
    open_rooms = [room for room in await RoomRepo(session).get_rooms_of_user(user.user_id)
                  if not room.is_closed]
    return not open_rooms or any(room.gifts_are_sent for room in open_rooms)


async def create_user_or_enable(tg_user: types.User,
                                session: AsyncSession) -> tuple[User, bool]:
    """
    Get the user, creating or re-enabling them; a user without a language
    gets the one detected from Telegram's language_code.
    :return: the user and whether it has just been created
    """
    language = resolve_language(tg_user.language_code)
    user_repo = UserRepo(session)
    user, created = await user_repo.get_or_create(
        user_id=tg_user.id,
        username=tg_user.username,
        first_name=tg_user.first_name,
        last_name=tg_user.last_name,
        language=language,
    )
    if created:
        logger.info(f'The new user [ID:{tg_user.id}] has been created')
    elif not user.language:
        await user_repo.update_user(tg_user.id, language=language)
        user.language = language

    if not user.is_active:
        await user_repo.enable_user(tg_user.id)
        logger.info(f'The user [ID:{tg_user.id}] has been enabled')
    return user, created
