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

scheduler = AsyncIOScheduler(
    jobstores=JOB_STORES,
)
