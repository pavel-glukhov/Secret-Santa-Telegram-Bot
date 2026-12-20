import logging
from datetime import datetime

import pytz
from aiogram import types
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext

from app.bot.formatting import format_html
from app.bot.keyboards.common import cancel_keyboard, generate_inline_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.prompt import edit_prompt

logger = logging.getLogger(__name__)


async def safe_delete_message(message: types.Message, log_prefix: str = ""):
    """
    Attempts to safely delete a user or bot message.
    Logs a warning if the deletion fails, but does not interrupt execution.

    :param message: Message object
    :param log_prefix: Prefix for logging (e.g., 'process_wishes')
    """
    try:
        await message.delete()
    except TelegramBadRequest as e:
        logger.warning(f"{log_prefix} Could not delete message {message.message_id}: {e}")
    except Exception as e:
        logger.error(f"{log_prefix} Error while deleting message {message.message_id}: {e}")


def to_user_timezone(datetime_obj: datetime, timezone_name: str | None) -> datetime:
    """Show scheduler times in the user's timezone (server time if it is not set)."""
    if timezone_name:
        return datetime_obj.astimezone(pytz.timezone(timezone_name))
    return datetime_obj


async def reply_text_too_long(bot_message: types.Message,
                              lang: TranslationMainSchema,
                              max_length: int) -> None:
    """
    Tell the user that the text exceeds max_length; the FSM state is kept,
    so the user can simply send a shorter text.
    """
    await bot_message.edit_text(
        text=format_html(lang.messages.validation.text_too_long, max_length=max_length),
        reply_markup=generate_inline_keyboard({lang.buttons.cancel_button: 'cancel'})
    )


async def prompt_text_too_long(state: FSMContext,
                               message: types.Message,
                               lang: TranslationMainSchema,
                               max_length: int) -> None:
    """
    Tell in the prompt that the text exceeds max_length; the FSM state is
    kept, so the user can simply send a shorter text.
    """
    await edit_prompt(state, message,
                      text=format_html(lang.messages.validation.text_too_long, max_length=max_length),
                      reply_markup=cancel_keyboard(lang))
