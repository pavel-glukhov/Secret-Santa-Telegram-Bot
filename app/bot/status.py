"""
The state of the running bot for the administrators (/status): the services,
the instance lock, the scheduler's jobs, the broadcast, the results of the
draws waiting to be sent.
"""
import asyncio
import logging
import time
from datetime import timezone

from app import __version__
from app.bot.communication import broadcast
from app.core.database.health import check_database
from app.core.database.repo.game_result import GameResultRepo
from app.core.health import instance_lock
from app.core.redis import get_redis_client
from app.core.scheduler.operations import EXCHANGE, FOLLOWUP, REMINDER, TaskScheduler

logger = logging.getLogger(__name__)

STARTED = time.monotonic()
OK, DOWN, NONE = '✅', '❌', '—'
NEXT_DRAWS = 5
CHECK_TIMEOUT = 5


def uptime(seconds: float) -> str:
    """'3d 4h 05m', '4h 05m' or '5m'."""
    minutes = int(seconds // 60)
    days, minutes = divmod(minutes, 24 * 60)
    hours, minutes = divmod(minutes, 60)
    if days:
        return f'{days}d {hours}h {minutes:02d}m'
    if hours:
        return f'{hours}h {minutes:02d}m'
    return f'{minutes}m'


def job_kind(job_id: str) -> str:
    """'draw' for '<room number>', the kind of '<room number>-<kind>', else 'other'."""
    if job_id.isdigit():
        return 'draw'
    number, _, kind = job_id.partition('-')
    if kind == FOLLOWUP:  # both belong to the gift day
        kind = EXCHANGE
    return kind if number.isdigit() and kind in (REMINDER, EXCHANGE) else 'other'


async def _ok(check) -> bool:
    try:
        return bool(await asyncio.wait_for(check(), CHECK_TIMEOUT))
    except Exception as e:  # a status must be shown whatever a service does
        logger.warning(f'A check for /status failed: {type(e).__name__}: {e}')
        return False


async def collect(session) -> dict:
    """The values of the status template, all of them already strings or numbers."""
    database = await _ok(check_database)
    redis_ok = await _ok(lambda: asyncio.to_thread(lambda: get_redis_client().ping()))

    holder = NONE
    if redis_ok:
        holder = get_redis_client().get(instance_lock.key) or NONE
    lock = f'{OK} {holder}' if holder == instance_lock.owner else f'⚠️ {holder}'

    jobs = TaskScheduler().get_all_tasks() if redis_ok else []
    counts = {'draw': 0, REMINDER: 0, EXCHANGE: 0, 'other': 0}
    for job in jobs:
        counts[job_kind(job.id)] += 1
    draws = sorted((job for job in jobs if job_kind(job.id) == 'draw' and job.next_run_time),
                   key=lambda job: job.next_run_time)
    next_draws = '\n'.join(
        f'  #{job.id} · {job.next_run_time.astimezone(timezone.utc):%Y-%m-%d %H:%M} UTC'
        for job in draws[:NEXT_DRAWS]) or f'  {NONE}'

    running = broadcast.progress() if redis_ok else None
    sending = f"{running['total'] - running['left']}/{running['total']}" if running else NONE
    waiting = await GameResultRepo(session).undelivered_santas() if database else []

    return {
        'version': __version__,
        'uptime': uptime(time.monotonic() - STARTED),
        'database': OK if database else DOWN,
        'redis': OK if redis_ok else DOWN,
        'lock': lock,
        'draws': counts['draw'],
        'reminders': counts[REMINDER],
        'exchanges': counts[EXCHANGE],
        'other_jobs': counts['other'],
        'next_draws': next_draws,
        'broadcast': sending,
        'waiting': len(waiting),
    }
