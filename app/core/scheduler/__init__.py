from apscheduler.jobstores.redis import RedisJobStore
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.core.config.app_config import AppConfig, load_config


def create_job_stores(config: AppConfig) -> dict:
    return {
        'default': RedisJobStore(
            db=int(config.redis.db or 0),
            host=config.redis.host,
            port=int(config.redis.port),
            password=config.redis.password or None,
        ),
    }


JOB_STORES = create_job_stores(load_config())

# A draw missed while the bot was stopped (deploy, crash) runs when it is back:
# APScheduler drops a job more than 1 second late by default.
JOB_DEFAULTS = {'misfire_grace_time': None}

scheduler = AsyncIOScheduler(
    jobstores=JOB_STORES,
    job_defaults=JOB_DEFAULTS,
)


def allow_late_runs() -> None:
    """Jobs stored by older versions keep the 1 second grace time: lift it."""
    for job in scheduler.get_jobs():
        if job.misfire_grace_time is not None:
            job.modify(misfire_grace_time=None)
