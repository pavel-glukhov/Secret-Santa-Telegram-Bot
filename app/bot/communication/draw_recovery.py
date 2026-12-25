"""
A scheduled draw is a job in Redis and rooms.draw_at in PostgreSQL. The
scheduler forgets a job as soon as it starts, so a draw the database or a
crash interrupted, and the draws of a lost Redis, are found by draw_at: it
stays until the results are sent. Their job is stored again, and
send_result_of_game goes on from where it stopped.
"""
import logging
from datetime import datetime, timezone

from app.bot.communication.draw_reminder import schedule_draw_reminder
from app.bot.communication.result_mailing import draw_is_running, send_result_of_game
from app.core.database.repo.rooms import RoomRepo
from app.core.database.sessions import get_session
from app.core.scheduler import scheduler
from app.core.scheduler.operations import TaskScheduler

logger = logging.getLogger(__name__)

JOB_ID = 'draw-recovery'
INTERVAL_MINUTES = 1


async def restore_draws() -> None:
    """
    At startup: the two places are made to agree, then the interrupted
    draws are looked for every INTERVAL_MINUTES. A failure is logged, the
    bot starts anyway.
    """
    try:
        await _sync_with_jobs()
        await recover_draws()
    except Exception:
        logger.exception('The interrupted draws could not be found, they are looked for again later.')
    scheduler.add_job(recover_draws, 'interval', minutes=INTERVAL_MINUTES, id=JOB_ID, replace_existing=True)


async def _sync_with_jobs() -> None:
    """
    draw_at is filled for the jobs of the versions that did not have it. A
    job with another time (Redis restored from an old backup) is moved.
    """
    # the draw of a room has the room number as its id
    jobs = {int(job.id): job for job in TaskScheduler().get_all_tasks() if job.id.isdigit()}
    async with get_session() as session:
        rooms = RoomRepo(session)
        planned = await rooms.planned_draws()
        for number, job in jobs.items():
            if number not in planned:
                await rooms.fill_draw_at(number, job.next_run_time)
    for number, draw_at in planned.items():
        if number in jobs and jobs[number].next_run_time != draw_at and TaskScheduler().get_task(number):
            logger.warning(f'The draw of the room [{number}] is moved to {draw_at}, the time in the database.')
            _schedule(number, draw_at)


async def recover_draws() -> int:
    """Store the missing jobs of the planned draws again; returns how many."""
    async with get_session() as session:
        numbers = [number for number in await RoomRepo(session).planned_draws() if _is_lost(number)]
        if not numbers:
            return 0
        # read again after the jobs were looked at: a draw is cancelled in the
        # database first, so one cancelled meanwhile is not in it any more
        planned = await RoomRepo(session).planned_draws(numbers)
    lost = {number: draw_at for number, draw_at in planned.items() if _is_lost(number)}
    for number, draw_at in lost.items():
        logger.warning(f'The draw of the room [{number}] planned for {draw_at} had no job: it is restored.')
        _schedule(number, draw_at)
    return len(lost)


def _is_lost(room_number: int) -> bool:
    return not draw_is_running(room_number) and TaskScheduler().get_task(room_number) is None


def _schedule(room_number: int, draw_at: datetime) -> None:
    """A time in the past runs at once."""
    TaskScheduler().remove_task(room_number)
    TaskScheduler().add_task(send_result_of_game, date_time=draw_at, task_id=room_number, room_number=room_number)
    if draw_at > datetime.now(timezone.utc):
        schedule_draw_reminder(room_number, draw_at)
