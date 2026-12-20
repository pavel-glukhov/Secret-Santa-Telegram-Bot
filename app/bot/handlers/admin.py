"""
Commands of the administrators (TELEGRAM_CHAT_ID and the superusers):
/stats and /broadcast. For everyone else the commands do not exist.
"""
import asyncio
import logging

from aiogram import F, Router, types
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.communication.broadcast import send_broadcast
from app.bot.communication.telegram_messaging import safe_send_message
from app.bot.filters.admin import IsAdmin
from app.bot.formatting import format_html
from app.bot.keyboards.common import generate_inline_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.states.admin_states import Broadcast
from app.core.database.repo.stats import StatsRepo
from app.core.scheduler.operations import TaskScheduler

logger = logging.getLogger(__name__)
router = Router()
router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())

MESSAGE_MAX_LENGTH = 4096
# broadcasts in progress; a task without a reference may be garbage collected
broadcast_tasks: set[asyncio.Task] = set()


@router.message(Command('stats'))
async def stats(message: types.Message,
                state: FSMContext,
                session: AsyncSession,
                lang: TranslationMainSchema):
    await state.clear()
    counts = await StatsRepo(session).collect()
    # the draw jobs are the ones named by the room number alone
    scheduled = sum(task.id.isdigit() for task in TaskScheduler().get_all_tasks())
    await message.answer(text=format_html(lang.messages.admin.stats, scheduled=scheduled, **counts))


@router.message(Command('broadcast'))
async def broadcast_start(message: types.Message,
                          state: FSMContext,
                          lang: TranslationMainSchema):
    await state.clear()
    await state.set_state(Broadcast.waiting_text)
    await message.answer(text=lang.messages.admin.broadcast_ask,
                         reply_markup=generate_inline_keyboard({lang.buttons.cancel_button: 'cancel'}))


@router.message(Broadcast.waiting_text, F.text)
async def broadcast_text(message: types.Message,
                         state: FSMContext,
                         session: AsyncSession,
                         lang: TranslationMainSchema):
    texts = lang.messages.admin
    # the formatting of the admin's message (bold, links...) as HTML
    text = message.html_text
    if len(text) > MESSAGE_MAX_LENGTH:
        return await message.answer(text=format_html(texts.broadcast_too_long,
                                                     length=len(text), max=MESSAGE_MAX_LENGTH))

    count = len(await StatsRepo(session).active_user_ids())
    if not count:
        await state.clear()
        return await message.answer(text=texts.broadcast_nobody)

    await state.update_data(text=text)
    await state.set_state(Broadcast.waiting_confirm)
    await message.answer(text=texts.broadcast_preview)
    await message.answer(text=text)
    await message.answer(
        text=format_html(texts.broadcast_confirm, count=count),
        reply_markup=generate_inline_keyboard({
            texts.broadcast_send_button: 'admin_broadcast_send',
            lang.buttons.cancel_button: 'cancel',
        }),
    )


@router.callback_query(Broadcast.waiting_confirm, F.data == 'admin_broadcast_send')
async def broadcast_send(callback: types.CallbackQuery,
                         state: FSMContext,
                         session: AsyncSession,
                         lang: TranslationMainSchema):
    text = (await state.get_data())['text']
    await state.clear()
    user_ids = await StatsRepo(session).active_user_ids()
    await callback.message.edit_text(text=format_html(lang.messages.admin.broadcast_started, count=len(user_ids)))
    logger.info(f'The admin [{callback.from_user.id}] started a broadcast to {len(user_ids)} users')

    task = asyncio.create_task(_broadcast(callback.from_user.id, user_ids, text, lang))
    broadcast_tasks.add(task)
    task.add_done_callback(broadcast_tasks.discard)


async def _broadcast(admin_id: int, user_ids: list[int], text: str, lang: TranslationMainSchema) -> None:
    """Sending takes minutes for thousands of users: it runs after the answer, then the admin gets a report."""
    stats = await send_broadcast(user_ids, text)
    await safe_send_message(user_id=admin_id, text=format_html(lang.messages.admin.broadcast_report, **stats))
