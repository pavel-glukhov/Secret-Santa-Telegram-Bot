"""
The prompt of an FSM flow: the bot message that asks for the next input and
is edited at every step while the user's answers are deleted.

Only the message id is kept in the FSM data, so the data stays
JSON-serializable (RedisStorage) and survives a restart of the bot.
"""
import logging

from aiogram import types
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State

logger = logging.getLogger(__name__)

PROMPT_MESSAGE_ID = 'prompt_message_id'


async def start_prompt(state: FSMContext, bot_message: types.Message) -> None:
    """Remember bot_message as the prompt of the current flow."""
    await state.update_data({PROMPT_MESSAGE_ID: bot_message.message_id})


async def edit_prompt(state: FSMContext,
                      message: types.Message,
                      text: str,
                      reply_markup: types.InlineKeyboardMarkup | None = None) -> None:
    """
    Show text in the prompt of the flow. message is any message of the chat
    (usually the user's answer). When the prompt is gone (deleted by the user)
    or unknown, a new message is sent and becomes the prompt.
    """
    message_id = (await state.get_data()).get(PROMPT_MESSAGE_ID)
    if message_id is not None:
        try:
            await message.bot.edit_message_text(
                text=text, chat_id=message.chat.id, message_id=message_id, reply_markup=reply_markup
            )
            return
        except TelegramBadRequest as e:
            if "message is not modified" in e.message:
                return
            logger.info(f"Prompt {message_id} in chat {message.chat.id} cannot be edited: {e.message}")

    new_prompt = await message.answer(text=text, reply_markup=reply_markup)
    await start_prompt(state, new_prompt)


async def start_flow(callback: types.CallbackQuery,
                     state: FSMContext,
                     new_state: State,
                     text: str,
                     reply_markup: types.InlineKeyboardMarkup | None = None,
                     **data) -> None:
    """
    Start an FSM flow from a button: the message with the button becomes
    the prompt showing text, data is stored and new_state is set.
    """
    prompt = await callback.message.edit_text(text=text, reply_markup=reply_markup)
    await state.update_data(data)
    await start_prompt(state, prompt)
    await state.set_state(new_state)
