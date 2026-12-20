"""
The last line of defence: an exception no handler caught.

The user is told that the action failed and the FSM state is reset, so the
bot is not stuck in a half-finished flow; the error is logged with the update.
Errors that need no reaction (message not modified, bot blocked by the user)
are only logged.
"""
import logging
from contextlib import suppress

from aiogram import Bot, Router
from aiogram.exceptions import (TelegramAPIError, TelegramBadRequest,
                                TelegramForbiddenError)
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.types import ErrorEvent, Update, User

from app.bot.keyboards.common import generate_inline_keyboard
from app.bot.loader import dp
from app.bot.languages.loader import language_return_dataclass, resolve_language
from app.core.database.repo.users import UserRepo
from app.core.database.sessions import get_session
from app.core.redis import get_redis_client

logger = logging.getLogger(__name__)
router = Router()

# used when the translations themselves cannot be loaded (Redis/DB down)
FALLBACK_TEXT = "😔 Something went wrong. Please try again later."

# Telegram answers that mean "nothing to do", not a bug
HARMLESS_BAD_REQUESTS = (
    "message is not modified",
    "query is too old",
    "message to delete not found",
)


@router.errors()
async def handle_error(event: ErrorEvent, bot: Bot) -> bool:
    exception = event.exception
    update = event.update
    user, chat_id = _user_and_chat(update)
    user_id = user.id if user else None

    if isinstance(exception, TelegramBadRequest) and any(
            text in exception.message for text in HARMLESS_BAD_REQUESTS):
        logger.debug(f"Update {update.update_id}: {exception.message}")
        return True
    if isinstance(exception, TelegramForbiddenError):
        logger.info(f"Update {update.update_id}: user [{user_id}] blocked the bot")
        return True

    logger.error(f"Unhandled error in update {update.update_id} from user [{user_id}]",
                 exc_info=exception)
    if user is None or chat_id is None:
        return True

    with suppress(Exception):
        await FSMContext(
            storage=dp.storage,
            key=StorageKey(bot_id=bot.id, chat_id=chat_id, user_id=user.id),
        ).clear()

    text, keyboard = await _error_message(user)
    try:
        await bot.send_message(chat_id=chat_id, text=text, reply_markup=keyboard)
    except TelegramAPIError as e:
        logger.warning(f"Could not tell user [{user_id}] about the error: {e}")
    return True


def _user_and_chat(update: Update) -> tuple[User | None, int | None]:
    if update.message:
        return update.message.from_user, update.message.chat.id
    if update.callback_query:
        query = update.callback_query
        chat_id = query.message.chat.id if query.message else query.from_user.id
        return query.from_user, chat_id
    return None, None


async def _error_message(user: User):
    """The error text in the user's language; English if it cannot be loaded."""
    try:
        async with get_session() as session:
            language = await UserRepo(session).get_user_language(user.id)
        lang = await language_return_dataclass(
            get_redis_client(), language or resolve_language(user.language_code)
        )
    except Exception as e:  # the error may come from the database or Redis itself
        logger.warning(f"Error message translation unavailable: {e}")
        return FALLBACK_TEXT, None
    keyboard = generate_inline_keyboard({lang.buttons.return_back_button: 'root_menu'})
    return lang.messages.errors.unexpected, keyboard
