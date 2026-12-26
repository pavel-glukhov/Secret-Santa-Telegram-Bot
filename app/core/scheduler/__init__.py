from contextvars import copy_context

from apscheduler.executors.asyncio import AsyncIOExecutor
from apscheduler.jobstores.redis import RedisJobStore
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.retry import Retry

from app.core.config.app_config import AppConfig, load_config
from app.core.health import CHECK_INTERVAL, monitor
from app.core.logs import new_context
from app.core.redis import ATTEMPTS, TIMEOUTS


class JobStore(RedisJobStore):
    """
    The scheduler is not asynchronous: while it waits for a Redis that does not answer, the whole bot stands still.
    The monitor checks Redis in a thread; until it answers, the scheduler does not try.
    """

    def get_due_jobs(self, now):
        if not monitor.redis_answers:
            raise RedisConnectionError('Redis does not answer')
        return super().get_due_jobs(now)


def create_job_stores(config: AppConfig) -> dict:
    return {
        'default': JobStore(
            db=int(config.redis.db or 0),
            host=config.redis.host,
            port=int(config.redis.port),
            password=config.redis.password or None,
            retry=Retry(*ATTEMPTS),
            **TIMEOUTS,
        ),
    }


class JobExecutor(AsyncIOExecutor):
    """
    The timer of the scheduler is set during the update of some user and remembers its context: without this the
    log of a draw would name a user who has nothing to do with it.
    """

    def _do_submit_job(self, job, run_times):
        def submit():
            new_context(job=job.id)
            super(JobExecutor, self)._do_submit_job(job, run_times)

        copy_context().run(submit)


JOB_STORES = create_job_stores(load_config())

# A draw missed while the bot was stopped (deploy, crash) runs when it is back:
# APScheduler drops a job more than 1 second late by default.
JOB_DEFAULTS = {'misfire_grace_time': None}

scheduler = AsyncIOScheduler(
    jobstores=JOB_STORES,
    executors={'default': JobExecutor()},
    job_defaults=JOB_DEFAULTS,
    # seconds until the next attempt when Redis did not answer
    jobstore_retry_interval=CHECK_INTERVAL,
)


def allow_late_runs() -> None:
    """Jobs stored by older versions keep the 1 second grace time: lift it."""
    for job in scheduler.get_jobs():
        if job.misfire_grace_time is not None:
            job.modify(misfire_grace_time=None)
