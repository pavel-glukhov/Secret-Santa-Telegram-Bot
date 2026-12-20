from redis import ConnectionPool, Redis
from redis.asyncio import Redis as AsyncRedis

from app.core.config.app_config import AppConfig, load_config


def create_redis_pool(config: AppConfig | None = None):
    config = config or load_config()
    return ConnectionPool(
        host=config.redis.host,
        port=int(config.redis.port),
        db=int(config.redis.db or 0),
        password=config.redis.password or None,
        decode_responses=True,
        encoding="utf-8",
        # fail fast instead of hanging when Redis is down
        socket_connect_timeout=5,
        socket_timeout=5,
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
        socket_connect_timeout=5,
        socket_timeout=5,
    )
