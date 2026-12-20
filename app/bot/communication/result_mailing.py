"""
The draw: when the scheduled time comes, every reachable member of the room
becomes the Secret Santa of the next one in a random cycle and gets the
recipient's details.
"""
import logging
import random
from dataclasses import dataclass
from datetime import date, datetime, timezone

from app.bot.communication.telegram_messaging import broadcaster, safe_send_message
from app.bot.communication.users_checker import checking_user_is_active
from app.bot.formatting import format_html
from app.bot.handlers.formatters import EXCHANGE_DATE_FORMAT, get_full_name
from app.bot.keyboards.common import generate_inline_keyboard
from app.bot.languages.loader import language_return_dataclass
from app.bot.languages.schemes import TranslationMainSchema
from app.core.database.models import Room, User
from app.core.database.repo.game_result import GameResultRepo
from app.core.database.repo.rooms import RoomRepo
from app.core.database.repo.wishes import WishRepo
from app.core.database.sessions import get_session
from app.core.redis import get_redis_client
from app.core.scheduler.operations import TaskScheduler

logger = logging.getLogger(__name__)

MIN_PLAYERS = 3


@dataclass
class Player:
    user: User
    wish: str | None
    lang: TranslationMainSchema


async def send_result_of_game(room_number: int, semaphore=None) -> None:
    """
    The job of a scheduled draw. semaphore is not used: it is accepted
    because jobs stored by older versions pass it.

    A room that is already closed or has results is skipped, so a job run
    twice (restored after a restart, misfire) never makes a second draw.
    """
    async with get_session() as session:
        room = await RoomRepo(session).get(room_number)
        if room is None:
            logger.warning(f'The draw for the room [{room_number}] was skipped: the room does not exist anymore.')
            return
        if room.is_closed or await GameResultRepo(session).get_room_id_count(room_number) > 0:
            logger.warning(f'The draw for the room [{room_number}] was skipped: it already took place.')
            return

        players = await _active_players(room, session)
        if len(players) < MIN_PLAYERS:
            await _insufficient_number_players(room, session)
            return

        pairs = draw_pairs(players)
        room_name, budget, gifts_are_sent = room.name, room.budget, room.gifts_are_sent
        exchange_date = room.exchange_date
        await GameResultRepo(session).save_draw(
            room, [(santa.user.user_id, recipient.user.user_id) for santa, recipient in pairs])
        logger.info(f'The draw for the room [{room_number}] took place: {len(pairs)} players.')

    await broadcaster([
        {
            'user_id': santa.user.user_id,
            'text': _result_text(santa, recipient, room_name, budget, gifts_are_sent, exchange_date),
            'reply_markup': generate_inline_keyboard({santa.lang.buttons.menu: 'start_menu'}),
        }
        for santa, recipient in pairs
    ])


def draw_pairs(players: list[Player]) -> list[tuple[Player, Player]]:
    """(santa, recipient) pairs: one random cycle, nobody draws themselves."""
    order = random.sample(players, len(players))
    return [(santa, order[(index + 1) % len(order)]) for index, santa in enumerate(order)]


async def _active_players(room: Room, session) -> list[Player]:
    """Members the bot can reach right now; the others take no part in the draw."""
    redis_client = get_redis_client()
    wishes = await WishRepo(session).get_room_wishes(room.number)
    players = []
    for member in await RoomRepo(session).get_list_members(room.number):
        if await checking_user_is_active(member.user_id, session):
            players.append(Player(user=member,
                                  wish=wishes.get(member.user_id),
                                  lang=await language_return_dataclass(redis_client, member.language)))
    return players


def _result_text(santa: Player, recipient: Player, room_name: str, budget: str,
                 gifts_are_sent: bool, exchange_date: date | None = None) -> str:
    lang = santa.lang
    user = recipient.user
    template = lang.message_formatter.message_text if gifts_are_sent else lang.message_formatter.message_text_in_person
    text = format_html(
        template,
        room_name=room_name,
        budget=budget,
        full_name=get_full_name(user) or lang.formatter.name_is_not_specified,
        address=user.get_address() or lang.message_formatter.address_is_not_specified,
        number=user.get_number() or lang.message_formatter.number_is_not_specified,
        receiver_wish=recipient.wish or lang.formatter.wish_is_not_specified,
    )
    if exchange_date:
        text += '\n\n' + format_html(lang.messages.rooms_menu.exchange_date.line,
                                     date=exchange_date.strftime(EXCHANGE_DATE_FORMAT))
    return text


async def _insufficient_number_players(room: Room, session) -> None:
    await RoomRepo(session).update(room.number, is_closed=True, closed_at=datetime.now(timezone.utc))
    TaskScheduler().remove_room_tasks(room.number)
    logger.info(f'Insufficient number of players for the room [{room.number}]. The room was closed.')

    # The owner may have deleted the account (rooms.owner_id is SET NULL).
    owner = await session.get(User, room.owner_id) if room.owner_id else None
    if owner is None:
        return
    lang = await language_return_dataclass(get_redis_client(), owner.language)
    await safe_send_message(
        user_id=owner.user_id,
        text=format_html(lang.result_mailing.message_text, room_name=room.name),
        reply_markup=generate_inline_keyboard({lang.buttons.menu: 'start_menu'}),
    )
