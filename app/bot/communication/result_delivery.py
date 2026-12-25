"""
Results of the draw that did not reach their Santa: the user blocked the bot
in between, the chat was not found (400), Telegram failed. The result stays
in game_results without result_delivered_at, and the Santa's id is kept in a
Redis set: as soon as the user writes to the bot or presses a button, the
result is sent again and the owner of the room learns it has arrived.
"""
import logging
from datetime import date

from aiogram import BaseMiddleware
from aiogram.types import Update

from app.bot.communication.telegram_messaging import DELIVERED, safe_send_message, send_message
from app.bot.dates import show_date
from app.bot.formatting import format_html
from app.bot.formatters import get_full_name
from app.bot.keyboards.common import generate_inline_keyboard
from app.bot.languages.loader import translation
from app.bot.languages.schemes import TranslationMainSchema
from app.core.database.models import User
from app.core.database.repo.game_result import GameResultRepo
from app.core.database.repo.wishes import WishRepo
from app.core.database.sessions import get_session
from app.core.redis import get_redis_client

logger = logging.getLogger(__name__)

PENDING_KEY = 'santa:pending_results'
LOCK_KEY = 'santa:pending_results:lock:{user_id}'
LOCK_SECONDS = 120


def result_text(lang: TranslationMainSchema, recipient: User, wish: str | None, room_name: str,
                budget: str, gifts_are_sent: bool, exchange_date: date | None = None) -> str:
    """The message with the recipient a Santa drew, in the Santa's language."""
    template = lang.message_formatter.message_text if gifts_are_sent else lang.message_formatter.message_text_in_person
    text = format_html(
        template,
        room_name=room_name,
        budget=budget,
        full_name=get_full_name(recipient) or lang.formatter.name_is_not_specified,
        address=recipient.get_address() or lang.message_formatter.address_is_not_specified,
        number=recipient.get_number() or lang.message_formatter.number_is_not_specified,
        receiver_wish=wish or lang.formatter.wish_is_not_specified,
    )
    if exchange_date:
        text += '\n\n' + format_html(lang.messages.rooms_menu.exchange_date.line,
                                     date=show_date(exchange_date))
    return text


def result_keyboard(lang: TranslationMainSchema):
    return generate_inline_keyboard({lang.buttons.menu: 'start_menu'})


def mark_pending(user_ids: list[int]) -> None:
    if user_ids:
        get_redis_client().sadd(PENDING_KEY, *user_ids)


async def resync_pending(session) -> int:
    """
    The Redis set made again from the database at the start: a result the
    bot could not send before a restart (or a lost Redis) is not forgotten.
    """
    user_ids = await GameResultRepo(session).undelivered_santas()
    redis_client = get_redis_client()
    pipe = redis_client.pipeline()
    pipe.delete(PENDING_KEY)
    if user_ids:
        pipe.sadd(PENDING_KEY, *user_ids)
    pipe.execute()
    if user_ids:
        logger.info(f'{len(user_ids)} Santas are waiting for the result of a draw.')
    return len(user_ids)


async def find_waiting_santas() -> None:
    """resync_pending at the start of the bot; a failure is logged, the bot starts anyway."""
    try:
        async with get_session() as session:
            await resync_pending(session)
    except Exception:
        logger.exception('The Santas waiting for the result of a draw could not be found.')


async def deliver_pending(user_id: int, session) -> int:
    """
    Send the user the results of the draws they did not get; returns how
    many were delivered. Nothing is done unless the user is in the set.
    """
    redis_client = get_redis_client()
    if not redis_client.sismember(PENDING_KEY, user_id):
        return 0
    lock = LOCK_KEY.format(user_id=user_id)
    if not redis_client.set(lock, 1, nx=True, ex=LOCK_SECONDS):
        return 0  # another update of the same user is sending them
    try:
        return await _deliver(user_id, session)
    finally:
        redis_client.delete(lock)


async def _deliver(user_id: int, session) -> int:
    results = GameResultRepo(session)
    santa = await session.get(User, user_id)
    pending = await results.undelivered_of(user_id) if santa else []
    lang = translation(santa.language) if santa else None
    delivered = left = 0
    for result in pending:
        room = result.room
        if result.recipient is None:
            # the recipient deleted the account: there is nothing to send
            await results.mark_delivered(room.id, [user_id])
            continue
        wish = (await WishRepo(session).get_room_wishes(room.number)).get(result.recipient_id)
        text = result_text(lang, result.recipient, wish, room.name, room.budget, room.gifts_are_sent,
                           room.exchange_date)
        if await send_message(user_id, text, reply_markup=result_keyboard(lang)) != DELIVERED:
            left += 1
            continue
        await results.mark_delivered(room.id, [user_id])
        delivered += 1
        logger.info(f'The result of the room [{room.number}] was delivered to [ID:{user_id}] late.')
        await _tell_owner_it_arrived(room, santa, session)
    if not left:
        get_redis_client().srem(PENDING_KEY, user_id)
    return delivered


async def tell_owner(owner_id: int, lang: TranslationMainSchema, template: str, **values) -> None:
    """A message about the results of a room with a button to the menu."""
    await safe_send_message(user_id=owner_id, text=format_html(template, **values), reply_markup=result_keyboard(lang))


async def _tell_owner_it_arrived(room, santa: User, session) -> None:
    if room.owner_id is None or room.owner_id == santa.user_id:
        return
    owner = await session.get(User, room.owner_id)
    if owner is None:
        return
    lang = translation(owner.language)
    await tell_owner(owner.user_id, lang, lang.result_mailing.delivered_late, room_name=room.name,
                     name=get_full_name(santa) or lang.formatter.name_is_not_specified)


class PendingResultsMiddleware(BaseMiddleware):
    """
    After an update of a user who is waiting for a result, the result is
    sent. Runs inside DatabaseMiddleware and uses its session; an error here
    never spoils the answer to the update itself.
    """

    async def __call__(self, handler, event: Update, data: dict):
        answer = await handler(event, data)
        from_user = data.get('event_from_user')
        if from_user is not None and 'session' in data:
            try:
                await deliver_pending(from_user.id, data['session'])
            except Exception:
                logger.exception(f'The results waiting for [ID:{from_user.id}] could not be sent.')
        return answer
