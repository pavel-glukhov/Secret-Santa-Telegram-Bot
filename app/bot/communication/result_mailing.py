"""
The draw: when the scheduled time comes, every reachable member of the room
becomes the Secret Santa of the next one in a random cycle and gets the
recipient's details. Pairs the owner excluded do not draw each other.
The owner is told who took no part because the bot could not reach them,
and whose result did not arrive (it is sent again when they write to the
bot, see result_delivery). An owner who only organizes the room takes no
part and is told the draw took place.
"""
import logging
from dataclasses import dataclass
from datetime import datetime, timezone

from app.bot.communication.result_delivery import mark_pending, result_keyboard, result_text
from app.bot.communication.telegram_messaging import safe_send_message, send_many
from app.bot.communication.users_checker import checking_user_is_active
from app.bot.formatting import format_html
from app.bot.handlers.formatters import get_full_name
from app.bot.keyboards.common import generate_inline_keyboard
from app.bot.languages.loader import language_return_dataclass
from app.bot.languages.schemes import TranslationMainSchema
from app.core.database.models import Room, User
from app.core.database.repo.exclusions import ExclusionRepo
from app.core.database.repo.game_result import GameResultRepo
from app.core.database.repo.rooms import RoomRepo
from app.core.database.repo.wishes import WishRepo
from app.core.database.sessions import get_session
from app.core.draw import Exclusions, random_cycle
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

        players, left_out = await _active_players(room, session)
        if len(players) < MIN_PLAYERS:
            await _insufficient_number_players(room, session)
            return

        excluded = {frozenset(pair) for pair in await ExclusionRepo(session).pairs(room_number)}
        pairs = draw_pairs(players, excluded)
        room_name, budget, gifts_are_sent, room_db_id = room.name, room.budget, room.gifts_are_sent, room.id
        organizer = None if room.owner_plays or room.owner_id is None else await session.get(User, room.owner_id)
        owner_player = next((player for player in players if player.user.user_id == room.owner_id), None)
        exchange_date = room.exchange_date
        await GameResultRepo(session).save_draw(
            room, [(santa.user.user_id, recipient.user.user_id) for santa, recipient in pairs])
        logger.info(f'The draw for the room [{room_number}] took place: {len(pairs)} players.')

    stats = await send_many([
        {
            'user_id': santa.user.user_id,
            'text': result_text(santa.lang, recipient.user, recipient.wish, room_name, budget, gifts_are_sent,
                                exchange_date),
            'reply_markup': result_keyboard(santa.lang),
        }
        for santa, recipient in pairs
    ])
    undelivered = set(stats.undelivered_ids)
    async with get_session() as session:
        await GameResultRepo(session).mark_delivered(
            room_db_id, [santa.user.user_id for santa, _ in pairs if santa.user.user_id not in undelivered])
    mark_pending(list(undelivered))
    not_reached = [santa.user for santa, _ in pairs if santa.user.user_id in undelivered]
    if organizer is not None:
        owner_lang = await language_return_dataclass(get_redis_client(), organizer.language)
        await safe_send_message(
            user_id=organizer.user_id,
            text=format_html(owner_lang.result_mailing.organizer_draw_done, room_name=room_name, count=len(pairs)),
            reply_markup=generate_inline_keyboard({owner_lang.buttons.menu: 'start_menu'}),
        )
        owner_id = organizer.user_id
    elif owner_player is not None:
        owner_id, owner_lang = owner_player.user.user_id, owner_player.lang
    else:
        return
    if left_out:
        await _tell_owner_who_was_left_out(owner_id, owner_lang, room_name, left_out)
    not_reached = [user for user in not_reached if user.user_id != owner_id]
    if not_reached:
        await _tell_owner(owner_id, owner_lang, owner_lang.result_mailing.not_delivered, room_name, not_reached)


def draw_pairs(players: list[Player], excluded: Exclusions = frozenset()) -> list[tuple[Player, Player]]:
    """
    (santa, recipient) pairs: one random cycle, nobody draws themselves and
    the excluded pairs of user ids do not draw each other. When the players
    present leave no such cycle, the exclusions are ignored.
    """
    by_id = {player.user.user_id: player for player in players}
    cycle = random_cycle(list(by_id), excluded)
    if cycle is None:
        logger.warning(f'No draw satisfies the exclusions of {len(players)} players: they are ignored.')
        cycle = random_cycle(list(by_id))
    order = [by_id[user_id] for user_id in cycle]
    return [(santa, order[(index + 1) % len(order)]) for index, santa in enumerate(order)]


async def _active_players(room: Room, session) -> tuple[list[Player], list[User]]:
    """
    Members the bot can reach right now, and the others: they blocked the
    bot, deleted the chat or are blocked by an administrator, and take no
    part in the draw. An owner who only
    organizes is neither.
    """
    redis_client = get_redis_client()
    wishes = await WishRepo(session).get_room_wishes(room.number)
    players, left_out = [], []
    for member in await RoomRepo(session).get_list_members(room.number):
        if not room.is_player(member.user_id):
            continue
        # a user blocked by an administrator cannot see the result or mark the gift
        if member.banned_at is None and await checking_user_is_active(member.user_id, session):
            players.append(Player(user=member,
                                  wish=wishes.get(member.user_id),
                                  lang=await language_return_dataclass(redis_client, member.language)))
        else:
            left_out.append(member)
    return players, left_out


async def _tell_owner_who_was_left_out(owner_id: int, lang: TranslationMainSchema, room_name: str,
                                       left_out: list[User]) -> None:
    await _tell_owner(owner_id, lang, lang.result_mailing.left_out, room_name, left_out)


async def _tell_owner(owner_id: int, lang: TranslationMainSchema, template: str, room_name: str,
                      users: list[User]) -> None:
    names = ', '.join(get_full_name(user) or lang.formatter.name_is_not_specified for user in users)
    await safe_send_message(
        user_id=owner_id,
        text=format_html(template, room_name=room_name, names=names),
        reply_markup=generate_inline_keyboard({lang.buttons.menu: 'start_menu'}),
    )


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
