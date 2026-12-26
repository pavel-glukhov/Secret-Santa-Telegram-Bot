from redis import ConnectionPool, Redis
from redis.asyncio import Redis as AsyncRedis
from redis.asyncio.retry import Retry as AsyncRetry
from redis.backoff import NoBackoff
from redis.retry import Retry

from app.core.config.app_config import AppConfig, load_config

# Fail fast instead of hanging when Redis is down. redis-py makes 10 more attempts with pauses by default: almost
# a minute, and the scheduler, which is not asynchronous, stops the whole bot for that time.
# One more attempt is needed: a connection opened before a restart of Redis is dead.
TIMEOUTS = {'socket_connect_timeout': 5, 'socket_timeout': 5}
ATTEMPTS = (NoBackoff(), 1)


def create_redis_pool(config: AppConfig | None = None):
    config = config or load_config()
    return ConnectionPool(
        host=config.redis.host,
        port=int(config.redis.port),
        db=int(config.redis.db or 0),
        password=config.redis.password or None,
        decode_responses=True,
        encoding="utf-8",
        retry=Retry(*ATTEMPTS),
        **TIMEOUTS,
    )


pool = create_redis_pool()


def get_redis_client():
    return Redis(connection_pool=pool)


def create_async_redis(config: AppConfig | None = None) -> AsyncRedis:
    """An asyncio client, for aiogram's RedisStorage."""
    config = config or load_config()
    return AsyncRedis(
        host=config.redis.host,
        port=int(config.redis.port),
        db=int(config.redis.db or 0),
        password=config.redis.password or None,
        retry=AsyncRetry(*ATTEMPTS),
        **TIMEOUTS,
    )
