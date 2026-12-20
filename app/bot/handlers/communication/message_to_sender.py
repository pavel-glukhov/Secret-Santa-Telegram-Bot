import logging

from aiogram import F, Router, types
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.filters.rooms import RoomAccess, room_action
from app.bot.handlers.communication.general_first_message import (TO_SANTA, relay_message,
                                                                  start_message_flow)
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.states.communication_states import MessageToSanta

logger = logging.getLogger(__name__)
router = Router()


@router.callback_query(room_action('closed-con-san'), RoomAccess('participant'))
async def message_to_santa(callback: types.CallbackQuery,
                           state: FSMContext,
                           lang: TranslationMainSchema,
                           room_number: int):
    await start_message_flow(callback, state, lang, room_number, TO_SANTA)


@router.message(MessageToSanta.waiting_message, F.text, RoomAccess('participant'))
async def completed_message_to_santa(message: types.Message,
                                     state: FSMContext,
                                     session: AsyncSession,
                                     lang: TranslationMainSchema):
    await relay_message(message, state, session, lang, TO_SANTA)
