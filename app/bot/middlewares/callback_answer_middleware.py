import logging

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery
from aiogram.utils.callback_answer import CallbackAnswer, CallbackAnswerMiddleware

logger = logging.getLogger(__name__)


class AutoCallbackAnswerMiddleware(CallbackAnswerMiddleware):
    """
    Answers every callback query once, after the handler, even when no handler
    took it or the handler failed: otherwise the button keeps spinning.
    Handlers must not call callback.answer() themselves; to answer with a text
    they set the ``callback_answer`` argument (aiogram CallbackAnswer).
    Register as an outer middleware of callback_query.
    """

    async def answer(self, event: CallbackQuery, callback_answer: CallbackAnswer) -> None:
        try:
            await super().answer(event, callback_answer)
        except TelegramBadRequest as e:
            # e.g. "query is too old": the bot was down when the button was pressed
            logger.debug(f"Callback query {event.id} was not answered: {e.message}")
