"""
After the draw: a Santa marks the gift as sent and gives its tracking number, a
recipient marks it as received and thanks the Santa, a mark made by mistake is
taken back, and the owner reveals the Santas to their
recipients, once.
"""
import logging
from datetime import datetime, timezone

from aiogram import F, Router, types
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.communication.telegram_messaging import broadcaster, safe_send_message
from app.bot.filters.rooms import RoomAccess, room_action
from app.bot.formatting import format_html
from app.bot.handlers.formatters import get_full_name
from app.bot.handlers.rooms.rooms_general_menu import (can_thank_santa, can_track, can_undo_received,
                                                     can_undo_sent, show_room_menu)
from app.bot.keyboards.common import back_keyboard, cancel_keyboard, generate_inline_keyboard
from app.bot.languages.loader import language_return_dataclass
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.prompt import edit_prompt, start_flow
from app.bot.states.rooms_states import TrackingNumber
from app.bot.utils import safe_delete_message
from app.bot.validation import parse_tracking
from app.core.database.models import User
from app.core.database.repo.game_result import GameResultRepo
from app.core.database.repo.rooms import RoomRepo
from app.core.database.repo.users import UserRepo
from app.core.redis import get_redis_client

logger = logging.getLogger(__name__)
router = Router()


@router.callback_query(room_action('gift-sent'), RoomAccess('member'))
async def gift_sent(callback: types.CallbackQuery,
                    session: AsyncSession,
                    lang: TranslationMainSchema,
                    room_number: int):
    results = GameResultRepo(session)
    given = await results.get_given(room_number, callback.from_user.id)
    if given is not None and given.sent_at is None:
        await results.mark(given, 'sent_at')
        room = await RoomRepo(session).get(room_number)
        logger.info(f'A gift of the room [{room_number}] was sent by [{callback.from_user.id}]')
        # a gift handed over in person needs no news: the recipient has it
        if room.gifts_are_sent and given.recipient is not None:
            await _notify(given.recipient, room, 'sent_notice')
    await show_room_menu(callback, session, lang, room_number)


@router.callback_query(room_action('gift-received'), RoomAccess('member'))
async def gift_received(callback: types.CallbackQuery,
                        session: AsyncSession,
                        lang: TranslationMainSchema,
                        room_number: int):
    results = GameResultRepo(session)
    received = await results.get_received(room_number, callback.from_user.id)
    if received is not None and received.received_at is None:
        await results.mark(received, 'received_at')
        room = await RoomRepo(session).get(room_number)
        logger.info(f'A gift of the room [{room_number}] was received by [{callback.from_user.id}]')
        if received.sender is not None:
            await _notify(received.sender, room, 'received_notice')
    await show_room_menu(callback, session, lang, room_number)


@router.callback_query(room_action('gift-sent-undo'), RoomAccess('member'))
async def gift_sent_undo(callback: types.CallbackQuery,
                         session: AsyncSession,
                         lang: TranslationMainSchema,
                         room_number: int):
    results = GameResultRepo(session)
    given = await results.get_given(room_number, callback.from_user.id)
    if given is not None and can_undo_sent(given):
        await results.unmark(given, 'sent_at', 'tracking')
        room = await RoomRepo(session).get(room_number)
        logger.info(f'[{callback.from_user.id}] took back "sent" in the room [{room_number}]')
        # the recipient was told only about a gift sent by post
        if room.gifts_are_sent and given.recipient is not None:
            await _notify(given.recipient, room, 'sent_undone_notice')
    await show_room_menu(callback, session, lang, room_number)


@router.callback_query(room_action('gift-received-undo'), RoomAccess('member'))
async def gift_received_undo(callback: types.CallbackQuery,
                             session: AsyncSession,
                             lang: TranslationMainSchema,
                             room_number: int):
    results = GameResultRepo(session)
    received = await results.get_received(room_number, callback.from_user.id)
    if received is not None and can_undo_received(received):
        await results.unmark(received, 'received_at')
        room = await RoomRepo(session).get(room_number)
        logger.info(f'[{callback.from_user.id}] took back "received" in the room [{room_number}]')
        if received.sender is not None:
            await _notify(received.sender, room, 'received_undone_notice')
    await show_room_menu(callback, session, lang, room_number)


@router.callback_query(room_action('track'), RoomAccess('member'))
async def ask_tracking(callback: types.CallbackQuery,
                       state: FSMContext,
                       session: AsyncSession,
                       lang: TranslationMainSchema,
                       room_number: int):
    given = await GameResultRepo(session).get_given(room_number, callback.from_user.id)
    room = await RoomRepo(session).get(room_number)
    if given is None or not can_track(given, room):
        return await show_room_menu(callback, session, lang, room_number)
    await start_flow(callback, state, TrackingNumber.waiting_for_number,
                     lang.messages.rooms_menu.gift_status.track_ask, cancel_keyboard(lang),
                     room_number=room_number)


@router.message(TrackingNumber.waiting_for_number, F.text, RoomAccess('member'))
async def save_tracking(message: types.Message,
                        state: FSMContext,
                        session: AsyncSession,
                        lang: TranslationMainSchema):
    room_number = (await state.get_data())['room_number']
    texts = lang.messages.rooms_menu.gift_status
    tracking = parse_tracking(message.text)
    await safe_delete_message(message, log_prefix='save_tracking')
    if tracking is None:
        return await edit_prompt(state, message, texts.track_error, cancel_keyboard(lang))

    results = GameResultRepo(session)
    given = await results.get_given(room_number, message.from_user.id)
    room = await RoomRepo(session).get(room_number)
    back = back_keyboard(lang, f'room_menu_{room_number}')
    if given is None or not can_track(given, room):
        # received while the Santa was typing
        await edit_prompt(state, message, texts.track_late, back)
        return await state.clear()
    await results.set_tracking(given, tracking)
    logger.info(f'A tracking number was given in the room [{room_number}] by [{message.from_user.id}]')
    await edit_prompt(state, message, format_html(texts.track_saved, tracking=tracking), back)
    await state.clear()
    if given.recipient is not None:
        await _notify(given.recipient, room, 'track_notice', tracking=tracking)


@router.callback_query(room_action('thank-santa'), RoomAccess('member'))
async def thank_santa(callback: types.CallbackQuery,
                      session: AsyncSession,
                      lang: TranslationMainSchema,
                      room_number: int):
    """The Santa knows the recipient anyway: the thanks come with the recipient's name."""
    results = GameResultRepo(session)
    received = await results.get_received(room_number, callback.from_user.id)
    room = await RoomRepo(session).get(room_number)
    if received is not None and can_thank_santa(received, room):
        await results.mark(received, 'thanked_at')
        logger.info(f'The recipient [{callback.from_user.id}] of the room [{room_number}] thanked the Santa')
        recipient = await UserRepo(session).get_user_or_none(callback.from_user.id)
        santa_lang = await language_return_dataclass(get_redis_client(), received.sender.language)
        await safe_send_message(
            user_id=received.sender.user_id,
            text=format_html(
                santa_lang.messages.rooms_menu.gift_status.thanks_notice, room_name=room.name,
                name=(recipient and get_full_name(recipient)) or santa_lang.formatter.name_is_not_specified),
            reply_markup=generate_inline_keyboard(
                {santa_lang.buttons.room_menu.subscribe.to_room: f'room_menu_{room_number}'}),
        )
    await show_room_menu(callback, session, lang, room_number)


@router.callback_query(room_action('reveal'), RoomAccess('owner'))
async def reveal_confirm(callback: types.CallbackQuery,
                         session: AsyncSession,
                         lang: TranslationMainSchema,
                         room_number: int):
    room = await RoomRepo(session).get(room_number)
    if not await _can_reveal(session, room):
        return await show_room_menu(callback, session, lang, room_number)

    await callback.message.edit_text(
        text=format_html(lang.messages.rooms_menu.gift_status.reveal_confirm, room_name=room.name),
        reply_markup=generate_inline_keyboard({
            lang.buttons.room_menu.user_room_buttons.reveal_yes: f'room_reveal-yes_{room_number}',
            lang.buttons.return_back_button: f'room_menu_{room_number}',
        }),
    )


@router.callback_query(room_action('reveal-yes'), RoomAccess('owner'))
async def reveal(callback: types.CallbackQuery,
                 session: AsyncSession,
                 lang: TranslationMainSchema,
                 room_number: int):
    rooms = RoomRepo(session)
    room = await rooms.get(room_number)
    if not await _can_reveal(session, room):
        return await show_room_menu(callback, session, lang, room_number)

    await rooms.update(room_number, revealed_at=datetime.now(timezone.utc))
    redis_client = get_redis_client()
    notices = []
    for pair in await GameResultRepo(session).get_room_pairs(room_number):
        if pair.sender is None or pair.recipient is None:
            continue
        recipient_lang = await language_return_dataclass(redis_client, pair.recipient.language)
        notices.append({
            'user_id': pair.recipient.user_id,
            'text': format_html(recipient_lang.messages.rooms_menu.gift_status.reveal_notice,
                                room_name=room.name,
                                name=get_full_name(pair.sender) or recipient_lang.formatter.name_is_not_specified),
            'reply_markup': generate_inline_keyboard(
                {recipient_lang.buttons.room_menu.subscribe.to_room: f'room_menu_{room_number}'}),
        })
    logger.info(f'The Santas of the room [{room_number}] were revealed to {len(notices)} players')
    await callback.message.edit_text(
        text=format_html(lang.messages.rooms_menu.gift_status.reveal_done, room_name=room.name),
        reply_markup=back_keyboard(lang, f'room_menu_{room_number}'),
    )
    await broadcaster(notices)


async def _can_reveal(session: AsyncSession, room) -> bool:
    """Once, and only after the draw."""
    return (room.revealed_at is None
            and await GameResultRepo(session).get_room_id_count(room.number) > 0)


async def _notify(user: User, room, text_key: str, **values) -> None:
    lang = await language_return_dataclass(get_redis_client(), user.language)
    await safe_send_message(
        user_id=user.user_id,
        text=format_html(getattr(lang.messages.rooms_menu.gift_status, text_key), room_name=room.name, **values),
        reply_markup=generate_inline_keyboard(
            {lang.buttons.room_menu.subscribe.to_room: f'room_menu_{room.number}'}),
    )
