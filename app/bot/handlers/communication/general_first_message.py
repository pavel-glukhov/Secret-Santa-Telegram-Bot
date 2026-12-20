"""
Anonymous chat after the draw: a Santa writes to the recipient
(MessageToRecipient) and the recipient to the Santa (MessageToSanta).
Both directions work the same way; Direction holds what differs.
"""
import logging
from dataclasses import dataclass
from typing import Literal

from aiogram import types
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.communication.telegram_messaging import safe_send_message
from app.bot.formatting import format_html
from app.bot.keyboards.common import back_keyboard, cancel_keyboard, generate_inline_keyboard
from app.bot.languages.loader import language_return_dataclass
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.prompt import edit_prompt, start_flow
from app.bot.states.communication_states import MessageToRecipient, MessageToSanta
from app.bot.utils import prompt_text_too_long, safe_delete_message
from app.core.database.models import User
from app.core.database.repo.communication import CommunicationRepo
from app.core.database.repo.game_result import GameResultRepo
from app.core.database.repo.rooms import RoomRepo
from app.core.database.repo.users import UserRepo
from app.core.redis import get_redis_client

logger = logging.getLogger(__name__)

TELEGRAM_TEXT_LIMIT = 4096
MESSAGE_MAX_LENGTH = 3000  # leaves room for the header of the relayed message


@dataclass(frozen=True)
class Direction:
    texts: Literal['message_to_recipient', 'message_to_sender']
    state: State
    reply_action: str  # the button under the relayed message answers back

    def texts_of(self, lang: TranslationMainSchema):
        return getattr(lang.messages.communication_menu, self.texts)

    async def addressee(self, session: AsyncSession, room_number: int, user_id: int) -> User | None:
        results = GameResultRepo(session)
        if self is TO_RECIPIENT:
            return await results.get_recipient(room_id=room_number, user_id=user_id)
        return await results.get_sender(room_id=room_number, user_id=user_id)


TO_RECIPIENT = Direction('message_to_recipient', MessageToRecipient.waiting_message, 'room_closed-con-san')
TO_SANTA = Direction('message_to_sender', MessageToSanta.waiting_message, 'room_closed-con-rec')


async def start_message_flow(callback: types.CallbackQuery,
                             state: FSMContext,
                             lang: TranslationMainSchema,
                             room_number: int,
                             direction: Direction) -> None:
    await start_flow(callback, state, direction.state,
                     text=direction.texts_of(lang).first_msg,
                     reply_markup=cancel_keyboard(lang),
                     room_number=room_number)


async def relay_message(message: types.Message,
                        state: FSMContext,
                        session: AsyncSession,
                        lang: TranslationMainSchema,
                        direction: Direction) -> None:
    """Send the text of message to the other side of the pair, anonymously."""
    text = message.text.strip()
    await safe_delete_message(message, log_prefix="relay_message")
    if not text:
        return await edit_prompt(state, message, direction.texts_of(lang).first_msg, cancel_keyboard(lang))

    user_id = message.from_user.id
    room = await RoomRepo(session).get((await state.get_data())['room_number'])
    addressee = await direction.addressee(session, room.number, user_id)

    addressee_lang = await language_return_dataclass(
        get_redis_client(), await UserRepo(session).get_user_language(addressee.user_id))
    relayed_text = format_html(direction.texts_of(addressee_lang).msg_text,
                               room_name=room.name, room_number=room.number, text_message=text)
    if len(text) > MESSAGE_MAX_LENGTH or len(relayed_text) > TELEGRAM_TEXT_LIMIT:
        return await prompt_text_too_long(state, message, lang, MESSAGE_MAX_LENGTH)

    delivered = await safe_send_message(user_id=addressee.user_id, text=relayed_text)
    if delivered:
        await CommunicationRepo(session).insert(recipient_id=addressee.user_id, sender_id=user_id,
                                                room=room, message=text)
        await safe_send_message(
            user_id=addressee.user_id,
            text=addressee_lang.messages.main_menu.allowed_actions,
            reply_markup=generate_inline_keyboard({
                addressee_lang.buttons.reply: f'{direction.reply_action}_{room.number}',
                addressee_lang.buttons.menu: 'root_menu',
            }),
        )
        logger.info(f'Message from [ID:{user_id}] to [ID:{addressee.user_id}] has been sent.')
    else:
        logger.warning(f'Message from [ID:{user_id}] to [ID:{addressee.user_id}] was not delivered.')

    texts = direction.texts_of(lang)
    await edit_prompt(state, message, texts.msg_was_sent if delivered else texts.msg_not_delivered,
                      back_keyboard(lang))
    await state.clear()
