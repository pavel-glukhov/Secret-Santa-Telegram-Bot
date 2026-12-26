import logging
from datetime import datetime
from collections.abc import Callable

from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_EXECUTED, EVENT_JOB_MISSED, JobExecutionEvent
from apscheduler.job import Job

from app.core import metrics
from app.core.scheduler import scheduler

logger = logging.getLogger(__name__)

# Jobs a room can have besides the draw itself.
REMINDER = 'reminder'
EXCHANGE = 'exchange'
# the day after the gift day
FOLLOWUP = 'followup'
ROOM_TASK_KINDS = (REMINDER, EXCHANGE, FOLLOWUP)


DRAW = 'draw'
PERIODIC = ('draw-recovery', 'group-cards', 'contacts-cleanup')
JOB_NAMES = (DRAW, *ROOM_TASK_KINDS, *PERIODIC)


def job_name(job_id: str) -> str:
    """What a job is, without the number of its room: one of JOB_NAMES or 'other'."""
    if job_id.isdigit():
        return DRAW
    number, _, kind = job_id.partition('-')
    name = kind if number.isdigit() else job_id
    return name if name in JOB_NAMES else 'other'


def room_task_id(room_number: int, kind: str | None = None) -> str:
    """The draw job has the room number as id (jobs stored by older versions
    too); the other jobs of the room are '<room number>-<kind>'."""
    return str(room_number) if kind is None else f'{room_number}-{kind}'


class TaskScheduler:
    def __init__(self):
        """
        Initialize TaskScheduler with a scheduler instance.
        """
        self.scheduler = scheduler

    def add_task(
            self,
            task_func: Callable,
            date_time: datetime,
            task_id: str,
            **kwargs
    ) -> Job:
        """
        Add new task to job store.

        :param task_func: Function to be scheduled
        :param date_time: Datetime when task should run
        :param task_id: Unique identifier for the task
        :param kwargs: Additional arguments for task_func
        :return: Scheduled Job instance
        """
        task = self.scheduler.add_job(
            task_func,
            'date',
            run_date=date_time,
            kwargs=kwargs,
            id=str(task_id)
        )
        logger.info(
            f'New task [{task_id}] has been set up on {task.next_run_time or date_time}'
        )
        return task

    def get_task(self, task_id: int) -> Job:
        """
        Get task from job store.

        :param task_id: Task identifier
        :return: Task instance or None if not found
        """
        return self.scheduler.get_job(str(task_id))

    def get_all_tasks(self) -> list[Job]:
        """
        Get all tasks from job store.

        :return: List of Job instances
        """
        return self.scheduler.get_jobs()

    def remove_room_tasks(self, room_number: int) -> None:
        """Remove the draw and every other job of the room."""
        for task_id in (room_task_id(room_number),
                        *(room_task_id(room_number, kind) for kind in ROOM_TASK_KINDS)):
            if task := self.scheduler.get_job(task_id):
                task.remove()
                logger.info(f'The task [{task_id}] has been removed.')

    def remove_task(self, task_id: int) -> bool:
        """
        Remove task from job store.

        :param task_id: Task identifier
        :return: True if task was removed, False if task not found
        """
        task = self.get_task(task_id)
        if task:
            task.remove()
            logger.info(f'The task [{task_id}] has been removed.')
            return True
        logger.debug(f'There is no task [{task_id}] to remove.')
        return False


RESULTS = {EVENT_JOB_EXECUTED: 'ok', EVENT_JOB_ERROR: 'error', EVENT_JOB_MISSED: 'missed'}
for _name in JOB_NAMES:
    for _result in RESULTS.values():
        metrics.JOBS.labels(_name, _result)


def _count_job(event: JobExecutionEvent) -> None:
    metrics.JOBS.labels(job_name(event.job_id), RESULTS[event.code]).inc()


scheduler.add_listener(_count_job, EVENT_JOB_EXECUTED | EVENT_JOB_ERROR | EVENT_JOB_MISSED)
