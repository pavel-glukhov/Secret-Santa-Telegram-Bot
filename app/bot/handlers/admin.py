"""
Commands of the administrators (TELEGRAM_CHAT_ID and the superusers):
/stats, /status, /broadcast and /admin (the admin panel, a Mini App, in
webhook mode). For everyone else the commands do not exist.
"""
import logging

from aiogram import F, Router, types
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import status as bot_status
from app.bot.communication import broadcast
from app.bot.filters.admin import IsAdmin
from app.bot.formatting import format_html
from app.bot.keyboards.common import admin_panel_button, generate_inline_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.states.admin_states import Broadcast
from app.core import runtime
from app.core.database.repo.admin_log import AdminLogRepo
from app.core.database.repo.stats import StatsRepo
from app.core.database.repo.users import UserRepo
from app.core.scheduler.operations import TaskScheduler

logger = logging.getLogger(__name__)
router = Router()
router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())

MESSAGE_MAX_LENGTH = 4096
# the task of the running broadcast (app.bot.communication.broadcast)
broadcast_tasks = broadcast.tasks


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


@router.message(Command('status'))
async def status(message: types.Message,
                 state: FSMContext,
                 session: AsyncSession,
                 lang: TranslationMainSchema):
    await state.clear()
    await message.answer(text=format_html(lang.messages.admin.status, **await bot_status.collect(session)))


@router.message(Command('admin'))
async def admin_panel(message: types.Message,
                      state: FSMContext,
                      lang: TranslationMainSchema):
    await state.clear()
    texts = lang.messages.admin
    if not runtime.webhook:
        return await message.answer(text=texts.panel_webhook_only)
    await message.answer(text=texts.panel, reply_markup=generate_inline_keyboard(admin_panel_button(lang)))


@router.message(Command('broadcast'))
async def broadcast_start(message: types.Message,
                          state: FSMContext,
                          lang: TranslationMainSchema):
    await state.clear()
    if running := broadcast.progress():
        return await message.answer(**_in_progress_view(running, lang))
    await state.set_state(Broadcast.waiting_text)
    await message.answer(text=lang.messages.admin.broadcast_ask,
                         reply_markup=generate_inline_keyboard({lang.buttons.cancel_button: 'cancel'}))


def _in_progress_view(running: dict, lang: TranslationMainSchema) -> dict:
    done = running['total'] - running['left']
    return {'text': format_html(lang.messages.admin.broadcast_in_progress, done=done, count=running['total']),
            'reply_markup': broadcast.stop_keyboard(lang)}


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
    language = await UserRepo(session).get_user_language(callback.from_user.id)
    if not broadcast.start_broadcast(callback.from_user.id, language, user_ids, text):
        # another administrator started one meanwhile
        running = broadcast.progress()
        view = _in_progress_view(running, lang) if running else {'text': lang.messages.admin.broadcast_not_running}
        return await callback.message.edit_text(**view)
    await callback.message.edit_text(text=format_html(lang.messages.admin.broadcast_started, count=len(user_ids)),
                                     reply_markup=broadcast.stop_keyboard(lang))
    # after the answer: a short broadcast may end while the database works
    await AdminLogRepo(session).add(callback.from_user.id, 'broadcast', details=len(user_ids))


@router.callback_query(F.data == broadcast.STOP_CALLBACK)
async def broadcast_stop(callback: types.CallbackQuery, session: AsyncSession, lang: TranslationMainSchema):
    texts = lang.messages.admin
    stopping = broadcast.stop_broadcast()
    if stopping:
        await AdminLogRepo(session).add(callback.from_user.id, 'broadcast_stop')
    await callback.message.edit_text(text=texts.broadcast_stopping if stopping else texts.broadcast_not_running)
