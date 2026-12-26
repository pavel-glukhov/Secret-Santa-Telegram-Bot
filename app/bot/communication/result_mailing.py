"""
The draw: when the scheduled time comes, every reachable member of the room
becomes the Secret Santa of the next one in a random cycle and gets the
recipient's details. Pairs the owner excluded do not draw each other.
The owner is told who took no part because the bot could not reach them,
and whose result did not arrive (it is sent again when they write to the
bot, see result_delivery), and that the exclusions could not be kept. An owner who only organizes the room takes no
part and is told the draw took place.
"""
import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy.exc import SQLAlchemyError

from app.bot.communication.result_delivery import mark_pending, result_keyboard, result_text, tell_owner
from app.bot.communication.telegram_messaging import send_many
from app.bot.communication.users_checker import TelegramUnavailable, checking_user_is_active
from app.bot.formatters import get_full_name
from app.bot.languages.loader import translation
from app.bot.languages.schemes import TranslationMainSchema
from app.core import metrics
from app.core.database.models import GameResult, Room, User
from app.core.database.repo.exclusions import ExclusionRepo
from app.core.database.repo.game_result import GameResultRepo
from app.core.database.repo.rooms import RoomRepo
from app.core.database.repo.wishes import WishRepo
from app.core.database.sessions import get_session
from app.core.draw import MIN_PLAYERS, Exclusions, Repeats, random_cycle
from app.core.logs import add_context
from app.services.rooms import close_room

logger = logging.getLogger(__name__)

# the rooms whose draw runs now: their job is already gone from the scheduler
_running: set[int] = set()


def draw_is_running(room_number: int) -> bool:
    return room_number in _running


async def send_result_of_game(room_number: int, semaphore=None) -> None:
    """
    The job of a scheduled draw. semaphore is not used: it is accepted
    because jobs stored by older versions pass it.

    A room that is already closed or has results is skipped, so a job run
    twice (restored after a restart, misfire) never makes a second draw.
    While rooms.draw_at is set the draw is not finished: an interrupted one
    is run again (draw_recovery) and only the results not sent yet are sent.
    """
    add_context(room=room_number)
    if draw_is_running(room_number):
        logger.warning(f'The draw for the room [{room_number}] was skipped: it is running.')
        return
    _running.add(room_number)
    try:
        room_db_id = await _hold_draw(room_number)
        if room_db_id is not None:
            await _mail_results(room_number, room_db_id)
    finally:
        _running.discard(room_number)


async def _hold_draw(room_number: int) -> int | None:
    """Draw the pairs and store them; returns rooms.id when there are results to send."""
    async with get_session() as session:
        room = await RoomRepo(session).get(room_number)
        if room is None:
            logger.warning(f'The draw for the room [{room_number}] was skipped: the room does not exist anymore.')
            return None
        drawn = await GameResultRepo(session).has_draw(room_number)
        if drawn and room.draw_at is not None:
            logger.warning(f'The draw for the room [{room_number}] was interrupted: the other results are sent.')
            return room.id
        if drawn or room.is_closed:
            logger.warning(f'The draw for the room [{room_number}] was skipped: it already took place.')
            if room.draw_at is not None:
                await GameResultRepo(session).finish_draw(room.id)
            return None

        try:
            players = await _active_players(room, session)
        except TelegramUnavailable as e:
            # draw_recovery runs the draw again in a minute
            logger.warning(f'The draw for the room [{room_number}] is put off, no connection to Telegram: {e}')
            metrics.DRAWS.labels('postponed').inc()
            await RoomRepo(session).fill_draw_at(room_number, datetime.now(timezone.utc))
            return None
        if len(players) < MIN_PLAYERS:
            await _insufficient_number_players(room, session)
            return None

        excluded = {frozenset(pair) for pair in await ExclusionRepo(session).pairs(room_number)}
        pairs = draw_pairs(players, excluded, await GameResultRepo(session).pairs_of(room.previous_id))
        await GameResultRepo(session).save_draw(
            room, [(santa.user_id, recipient.user_id) for santa, recipient in pairs])
        metrics.DRAWS.labels('held').inc()
        logger.info(f'The draw for the room [{room_number}] took place: {len(pairs)} players.')
        return room.id


async def _mail_results(room_number: int, room_db_id: int) -> None:
    """
    Send the stored results that were not delivered, then tell the owner how
    it went. Everything comes from the database, so that a draw interrupted
    at any point goes on in the same way.
    """
    async with get_session() as session:
        room = await RoomRepo(session).get(room_number)
        if room is None:
            return
        pairs = [pair for pair in await GameResultRepo(session).get_room_pairs(room_number) if pair.sender is not None]
        wishes = await WishRepo(session).get_room_wishes(room_number)
        excluded = {frozenset(pair) for pair in await ExclusionRepo(session).pairs(room_number)}
        messages = []
        for pair in pairs:
            # without a recipient (the account was deleted) there is nothing to send
            if pair.result_delivered_at is None and pair.recipient is not None:
                lang = translation(pair.sender.language)
                messages.append({
                    'user_id': pair.sender_id,
                    'text': result_text(lang, pair.recipient, wishes.get(pair.recipient_id), room.name, room.budget,
                                        room.gifts_are_sent, room.exchange_date),
                    'reply_markup': result_keyboard(lang),
                })

    # one mark at a time: a big room does not take every connection of the pool
    marking = asyncio.Lock()

    async def mark(user_id: int) -> None:
        async with marking:
            try:
                async with get_session() as session:
                    await GameResultRepo(session).mark_delivered(room_db_id, [user_id])
            except (SQLAlchemyError, OSError):
                # the others are sent all the same, the mark is repeated below
                logger.exception(f'The result sent to [ID:{user_id}] was not marked as delivered.')

    stats = await send_many(messages, on_delivered=mark)
    undelivered = set(stats.undelivered_ids)
    async with get_session() as session:
        await GameResultRepo(session).mark_delivered(
            room_db_id, [message['user_id'] for message in messages if message['user_id'] not in undelivered])
        await _report_to_owner(room, pairs, undelivered, excluded, session)
        await GameResultRepo(session).finish_draw(room_db_id)
    logger.info(f'The draw for the room [{room_number}] is finished: {stats.delivered} of {len(messages)} '
                f'results were delivered.')
    # only now: until draw_at is empty the results belong to this mailing
    mark_pending(list(undelivered))


async def _report_to_owner(room: Room, pairs: list[GameResult], undelivered: set[int], excluded: Exclusions,
                           session) -> None:
    """
    An organizer: the draw took place. Every owner in reach: who took no
    part, whose result did not arrive and that the exclusions were not kept.
    """
    owner = await session.get(User, room.owner_id) if room.owner_id else None
    santas = {pair.sender_id for pair in pairs}
    if owner is None or (room.owner_plays and owner.user_id not in santas):
        return
    lang = translation(owner.language)
    texts = lang.result_mailing
    if not room.owner_plays:
        await tell_owner(owner.user_id, lang, texts.organizer_draw_done, room_name=room.name, count=len(pairs))
    members = await RoomRepo(session).get_list_members(room.number)
    if left_out := [user for user in members if room.is_player(user.user_id) and user.user_id not in santas]:
        await tell_owner(owner.user_id, lang, texts.left_out, room_name=room.name, names=_names(left_out, lang))
    # which pair it is stays a secret of the draw
    if any(frozenset((pair.sender_id, pair.recipient_id)) in excluded for pair in pairs):
        await tell_owner(owner.user_id, lang, texts.exclusions_ignored, room_name=room.name)
    if not_reached := [pair.sender for pair in pairs
                       if pair.sender_id in undelivered and pair.sender_id != owner.user_id]:
        await tell_owner(owner.user_id, lang, texts.not_delivered, room_name=room.name,
                         names=_names(not_reached, lang))


def _names(users: list[User], lang: TranslationMainSchema) -> str:
    return ', '.join(get_full_name(user) or lang.formatter.name_is_not_specified for user in users)


def draw_pairs(players: list[User], excluded: Exclusions = frozenset(),
               repeats: Repeats = frozenset()) -> list[tuple[User, User]]:
    """
    (santa, recipient) pairs: one random cycle, nobody draws themselves and
    the excluded pairs of user ids do not draw each other. Nobody draws the
    recipient they had in the game before (repeats) if it can be avoided.
    When the players present leave no such cycle, the repeats are allowed
    first, then the exclusions are ignored.
    """
    by_id = {player.user_id: player for player in players}
    ids = list(by_id)
    cycle = random_cycle(ids, excluded, repeats)
    if cycle is None and repeats:
        logger.info(f'The pairs of the game before cannot all be avoided among {len(players)} players.')
        cycle = random_cycle(ids, excluded)
    if cycle is None:
        logger.warning(f'No draw satisfies the exclusions of {len(players)} players: they are ignored.')
        cycle = random_cycle(ids, repeats=repeats) or random_cycle(ids)
    order = [by_id[user_id] for user_id in cycle]
    return [(santa, order[(index + 1) % len(order)]) for index, santa in enumerate(order)]


async def _active_players(room: Room, session) -> list[User]:
    """
    Members the bot can reach right now. The others blocked the bot, deleted
    the chat or are blocked by an administrator, and take no part in the
    draw, as an owner who only organizes.
    """
    players = []
    for member in await RoomRepo(session).get_list_members(room.number):
        if not room.is_player(member.user_id):
            continue
        # a user blocked by an administrator cannot see the result or mark the gift
        if member.banned_at is None and await checking_user_is_active(member.user_id, session):
            players.append(member)
    return players


async def _insufficient_number_players(room: Room, session) -> None:
    await close_room(session, room.number)
    metrics.DRAWS.labels('not_enough_players').inc()
    logger.info(f'Insufficient number of players for the room [{room.number}]. The room was closed.')

    # The owner may have deleted the account (rooms.owner_id is SET NULL).
    owner = await session.get(User, room.owner_id) if room.owner_id else None
    if owner is None:
        return
    lang = translation(owner.language)
    await tell_owner(owner.user_id, lang, lang.result_mailing.message_text, room_name=room.name)
