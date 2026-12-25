"""ChangeBudget flow (owner): the new budget of the room."""
import logging

from aiogram import F, Router, types
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.filters.rooms import RoomAccess, room_action
from app.bot.formatting import format_html
from app.bot.keyboards.common import back_keyboard, cancel_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.prompt import edit_prompt, start_flow
from app.bot.states.rooms_states import ChangeBudget
from app.bot.utils import safe_delete_message
from app.bot.validation import ROOM_BUDGET_MAX_LENGTH
from app.core.database.repo.rooms import RoomRepo

logger = logging.getLogger(__name__)
router = Router()


@router.callback_query(room_action('change-budget'), RoomAccess('owner'))
async def change_room_budget(callback: types.CallbackQuery,
                             state: FSMContext,
                             lang: TranslationMainSchema,
                             room_number: int):
    await start_flow(callback, state, ChangeBudget.waiting_for_budget,
                     lang.messages.rooms_menu.change_budget.change_budget_first_msg, cancel_keyboard(lang),
                     room_number=room_number)


@router.message(ChangeBudget.waiting_for_budget, F.text, RoomAccess('owner'))
async def process_changing_budget(message: types.Message,
                                  state: FSMContext,
                                  session: AsyncSession,
                                  lang: TranslationMainSchema):
    new_budget = message.text
    await safe_delete_message(message, log_prefix="process_changing_budget")
    texts = lang.messages.rooms_menu.change_budget

    if len(new_budget) > ROOM_BUDGET_MAX_LENGTH:
        return await edit_prompt(state, message, lang.messages.validation.long_budget, cancel_keyboard(lang))

    room_number = (await state.get_data())['room_number']
    await RoomRepo(session).update(room_number, budget=new_budget)
    logger.info(f'The user [{message.from_user.id}] changed the budget of the room [{room_number}]')

    await edit_prompt(state, message,
                      format_html(texts.change_budget_second_msg, room_number=room_number, new_budget=new_budget),
                      back_keyboard(lang, f"room_config_{room_number}"))
    await state.clear()
