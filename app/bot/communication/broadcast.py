"""
A message of the administrator to every active user, kept in Redis so that a
restart or a deploy in the middle does not lose it.

The recipients wait in a Redis list, the counts and the text in a hash. A user
leaves the list only after the message to them was sent: after a restart the
broadcast goes on from the first user not yet done (resume_broadcast at
startup). A crash between a send and its mark can repeat the message to that
one user, never skip anyone. One broadcast at a time: the instance lock makes
sure only one bot works with the Redis database.
"""
import asyncio
import logging
import time

from aiogram.types import InlineKeyboardMarkup

from app.bot.communication.telegram_messaging import BLOCKED, DELIVERED, FAILED, safe_send_message, send_message
from app.bot.formatting import format_html
from app.bot.keyboards.common import generate_inline_keyboard
from app.bot.languages.loader import translation
from app.core.database.repo.users import UserRepo
from app.core.database.sessions import get_session
from app.core.redis import get_redis_client

logger = logging.getLogger(__name__)

STATE_KEY = 'santa:broadcast'
QUEUE_KEY = 'santa:broadcast:queue'
RUNNING, STOPPING = 'running', 'stopping'
STOP_CALLBACK = 'admin_broadcast_stop'

# the running broadcast; a task without a reference may be garbage collected
tasks: set[asyncio.Task] = set()


def progress() -> dict | None:
    """The broadcast in progress: text, counts, how many are left; None when there is none."""
    redis = get_redis_client()
    state = redis.hgetall(STATE_KEY)
    if not state:
        return None
    counts = {key: int(state.get(key, 0)) for key in ('total', DELIVERED, BLOCKED, FAILED)}
    return {**state, **counts, 'left': redis.llen(QUEUE_KEY)}


def start_broadcast(admin_id: int, admin_language: str, user_ids: list[int], text: str) -> bool:
    """Store the broadcast and start sending; False when another one is in progress."""
    redis = get_redis_client()
    state = {'admin_id': admin_id, 'language': admin_language or '', 'text': text, 'status': RUNNING,
             'total': len(user_ids), DELIVERED: 0, BLOCKED: 0, FAILED: 0, 'started_at': time.time()}
    # HSETNX on the status: two admins pressing "Send" at once start one broadcast
    if not redis.hsetnx(STATE_KEY, 'status', RUNNING):
        return False
    with redis.pipeline() as pipe:
        pipe.delete(QUEUE_KEY)
        if user_ids:
            pipe.rpush(QUEUE_KEY, *user_ids)
        pipe.hset(STATE_KEY, mapping=state)
        pipe.execute()
    _run()
    logger.info(f'The admin [{admin_id}] started a broadcast to {len(user_ids)} users')
    return True


def resume_broadcast() -> bool:
    """At startup: go on with a broadcast a restart interrupted. True when there was one."""
    state = progress()
    if state is None:
        return False
    logger.warning(f"Resuming the broadcast of the admin [{state['admin_id']}]: {state['left']} of "
                   f"{state['total']} users left")
    _run(resumed=True)
    return True


def stop_broadcast() -> bool:
    """Ask the running broadcast to stop after the current message; False when there is none."""
    redis = get_redis_client()
    if not redis.exists(STATE_KEY):
        return False
    redis.hset(STATE_KEY, 'status', STOPPING)
    logger.info('The broadcast is being stopped')
    return True


async def cancel_broadcast() -> None:
    """
    At shutdown, before the bot session is closed and the instance lock freed:
    the user being sent to stays in the queue, the next start sends to them.
    """
    for task in list(tasks):
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


def stop_keyboard(lang) -> InlineKeyboardMarkup:
    return generate_inline_keyboard({lang.messages.admin.broadcast_stop_button: STOP_CALLBACK})


async def _disable(user_id: int) -> None:
    """A user who blocked the bot; a database error is logged, the broadcast goes on."""
    try:
        async with get_session() as session:
            await UserRepo(session).disable_user(user_id)
    except Exception:
        logger.exception(f"The user [ID:{user_id}] blocked the bot but could not be disabled")


def _run(resumed: bool = False) -> None:
    task = asyncio.create_task(_send_all(resumed))
    tasks.add(task)
    task.add_done_callback(_finished)


def _finished(task: asyncio.Task) -> None:
    tasks.discard(task)
    # nobody awaits the task: without this a failure would leave no trace
    if not task.cancelled() and task.exception():
        logger.error('The broadcast was interrupted, it goes on at the next start of the bot',
                     exc_info=task.exception())


async def _send_all(resumed: bool) -> None:
    redis = get_redis_client()
    state = redis.hgetall(STATE_KEY)
    admin_id, text = int(state['admin_id']), state['text']
    lang = translation(state.get('language') or None)
    if resumed:
        await safe_send_message(admin_id, format_html(lang.messages.admin.broadcast_resumed,
                                                      left=redis.llen(QUEUE_KEY), count=state['total']),
                                reply_markup=stop_keyboard(lang))

    stopped = False
    while (user_id := redis.lindex(QUEUE_KEY, 0)) is not None:
        if redis.hget(STATE_KEY, 'status') == STOPPING:
            stopped = True
            break
        outcome = await send_message(int(user_id), text)
        if outcome == BLOCKED:
            await _disable(int(user_id))
        with redis.pipeline() as pipe:
            pipe.lpop(QUEUE_KEY)
            pipe.hincrby(STATE_KEY, outcome, 1)
            pipe.execute()

    final = progress()
    with redis.pipeline() as pipe:
        pipe.delete(QUEUE_KEY, STATE_KEY)
        pipe.execute()
    counts = {key: final[key] for key in (DELIVERED, BLOCKED, FAILED)}
    logger.info(f'Broadcast {"stopped" if stopped else "finished"}: delivered {counts[DELIVERED]}, '
                f'blocked {counts[BLOCKED]}, failed {counts[FAILED]}, not sent {final["left"]}')
    report = format_html(lang.messages.admin.broadcast_report, **counts)
    if stopped:
        report += '\n' + format_html(lang.messages.admin.broadcast_stopped, left=final['left'])
    await safe_send_message(admin_id, report)

