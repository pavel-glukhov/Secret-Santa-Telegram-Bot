"""
The invitation to a room posted in a group chat: how many play, the budget,
the day of the draw and a button that opens the private chat with the bot.

It is the only thing the bot does in a group. The owner of the room picks the
group in Telegram (a ?startgroup= link), which sends "/start group_<number>"
there; PrivateChatsMiddleware gives it to publish_card and drops everything
else, so that no menu can ever open in a group. No names or wishes are shown.

The card is kept up to date: at once when a player joins or leaves, and by a
job every minute after any other change of the room.
"""
import asyncio
import hashlib
import logging
import re
from contextlib import suppress

from aiogram.exceptions import (TelegramAPIError, TelegramBadRequest, TelegramNetworkError, TelegramRetryAfter,
                                TelegramServerError)
from aiogram.types import InlineKeyboardMarkup, Message

from app.bot.communication import telegram_messaging
from app.bot.formatting import format_html
from app.bot.handlers.rooms.rooms_general_menu import invitation_url
from app.bot.keyboards.common import generate_inline_keyboard
from app.bot.languages.loader import language_return_dataclass
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.loader import bot
from app.bot.utils import to_user_timezone
from app.bot.validation import parse_room_number
from app.core.config.app_config import load_config
from app.core.database.models import GroupCard, Room, User
from app.core.database.repo.game_result import GameResultRepo
from app.core.database.repo.group_cards import GroupCardRepo
from app.core.database.repo.rooms import RoomRepo, with_utc
from app.core.database.sessions import get_session
from app.core.redis import get_redis_client
from app.core.scheduler import scheduler

logger = logging.getLogger(__name__)

JOB_ID = 'group-cards'
INTERVAL_MINUTES = 1
DATE_FORMAT = '%d.%m.%Y'
COMMAND_RE = re.compile(r'/start(?:@(\w+))? group_([0-9]+)')

# cards are posted and edited one at a time: two edits never race
_lock = asyncio.Lock()


def schedule_group_cards() -> None:
    scheduler.add_job(refresh_cards, 'interval', minutes=INTERVAL_MINUTES, id=JOB_ID, replace_existing=True)


def requested_room(text: str | None) -> int | None:
    """The room of "/start group_<number>" addressed to this bot."""
    match = COMMAND_RE.fullmatch((text or '').strip())
    if match is None:
        return None
    mention, number = match.groups()
    if mention and mention.lower() != (load_config().bot.telegram_login or '').lower():
        return None
    return parse_room_number(number)


async def publish_card(message: Message) -> None:
    """
    Post the card in the group of the message if its sender owns the room;
    anybody else gets no answer. Never raises: an error must not be told to
    the group.
    """
    room_number = requested_room(message.text)
    if room_number is None or message.from_user is None:
        return
    try:
        async with _lock, get_session() as session:
            await _publish(message, room_number, session)
    except Exception:
        logger.exception(f'The card of the room [{room_number}] could not be posted.')


async def _publish(message: Message, room_number: int, session) -> None:
    room = await RoomRepo(session).get(room_number)
    if room is None or room.owner_id != message.from_user.id:
        logger.warning(f'[ID:{message.from_user.id}] does not own the room [{room_number}]: no card in the group.')
        return
    owner = await session.get(User, room.owner_id)
    if owner.banned_at is not None:
        return
    lang = await language_return_dataclass(get_redis_client(), owner.language)
    failed = format_html(lang.messages.rooms_menu.group_card.failed, room_name=room.name)
    if room.is_closed:
        await telegram_messaging.safe_send_message(owner.user_id, failed)
        return

    text, keyboard, _ = await _view(room, lang, session)
    try:
        await telegram_messaging.limiter.wait()
        sent = await bot.send_message(message.chat.id, text, reply_markup=keyboard,
                                      message_thread_id=message.message_thread_id if message.is_topic_message else None)
    except TelegramAPIError as e:
        logger.warning(f'The card of the room [{room_number}] was not posted in the chat [{message.chat.id}]: {e}')
        await telegram_messaging.safe_send_message(owner.user_id, failed)
        return
    replaced = await GroupCardRepo(session).save(room.id, message.chat.id, sent.message_id, owner.language,
                                                 _fingerprint(text, keyboard))
    logger.info(f'The card of the room [{room_number}] was posted in a group.')
    if replaced is not None:
        # one card of a room in a group; an old message cannot be deleted any more
        with suppress(TelegramAPIError):
            await bot.delete_message(message.chat.id, replaced)


async def refresh_cards(room_number: int | None = None) -> None:
    """Edit the cards (of one room, or all) that do not show the room as it is now. Never raises."""
    try:
        async with _lock, get_session() as session:
            for card, room in await GroupCardRepo(session).cards(room_number):
                await _refresh(card, room, session)
    except Exception:
        logger.exception('The cards in the groups could not be updated.')


async def _refresh(card: GroupCard, room: Room | None, session) -> None:
    cards = GroupCardRepo(session)
    lang = await language_return_dataclass(get_redis_client(), card.language)
    text, keyboard, final = await _view(room, lang, session)
    shown = _fingerprint(text, keyboard)
    if shown != card.shown:
        try:
            await telegram_messaging.limiter.wait()
            await bot.edit_message_text(text, chat_id=card.chat_id, message_id=card.message_id, reply_markup=keyboard)
        except (TelegramRetryAfter, TelegramNetworkError, TelegramServerError) as e:
            logger.info(f'A card in a group is updated later: {type(e).__name__}')
            return
        except TelegramAPIError as e:
            if not (isinstance(e, TelegramBadRequest) and 'message is not modified' in e.message):
                # the card was deleted or the bot removed from the group
                logger.info(f'A card in a group is not updated any more: {e}')
                await cards.delete(card)
                return
        await cards.set_shown(card, shown)
    if final:
        await cards.delete(card)


async def _view(room: Room | None, lang: TranslationMainSchema,
                session) -> tuple[str, InlineKeyboardMarkup | None, bool]:
    """The text, the button and whether the card never changes again."""
    texts = lang.messages.rooms_menu.group_card
    if room is None:
        return texts.cancelled, None, True
    if room.is_closed:
        if players := await GameResultRepo(session).get_room_id_count(room.number):
            return format_html(texts.drawn, room_name=room.name, count=players), None, True
        # closed for lack of players or by an administrator: it may be opened again
        return format_html(texts.closed, room_name=room.name), None, False

    draw = texts.draw_not_set
    if room.draw_at:
        owner = await session.get(User, room.owner_id) if room.owner_id else None
        day = to_user_timezone(with_utc(room.draw_at).astimezone(), owner.timezone if owner else None)
        draw = format_html(texts.draw_day, date=day.strftime(DATE_FORMAT))
    text = format_html(texts.open, room_name=room.name, budget=room.budget, count=len(room.players), draw=draw)
    keyboard = generate_inline_keyboard(
        {lang.buttons.room_menu.user_room_buttons.group_join: {'url': invitation_url(room.number)}})
    return text, keyboard, False


def _fingerprint(text: str, keyboard: InlineKeyboardMarkup | None) -> str:
    return hashlib.sha256(f'{text}\n{keyboard.model_dump_json() if keyboard else ""}'.encode()).hexdigest()
