import asyncio
import logging
from datetime import timedelta

from aiogram import Bot, Dispatcher
from aiogram.exceptions import (TelegramAPIError, TelegramNetworkError,
                                TelegramUnauthorizedError)
from aiogram.fsm.storage.base import BaseStorage
from aiogram.fsm.storage.redis import RedisStorage
from pydantic import ValidationError
from redis.exceptions import RedisError

from app.bot.communication.broadcast import resume_broadcast
from app.bot.communication.contacts_cleanup import schedule_contacts_cleanup
from app.bot.communication.draw_recovery import restore_draws
from app.bot.communication.exchange_reminder import schedule_missing_followups
from app.bot.communication.group_cards import schedule_group_cards
from app.bot.communication.result_delivery import find_waiting_santas
from app.bot.languages.loader import load_language_files_to_redis
from app.bot.loader import bot, dp
from app.bot.register_middlewares import register_middlewares
from app.bot.register_routers import register_routers
from app.core.config.app_config import AppConfig, setup_logging
from app.core.config.app_config_validation import validate_room_length_value
from app.core.database.health import check_database
from app.core.health import instance_lock, monitor
from app.core.redis import create_async_redis, get_redis_client
from app.core.scheduler import allow_late_runs, scheduler

logger = logging.getLogger(__name__)

# seconds each external service may take to answer at startup
SERVICE_CHECK_TIMEOUT = 10

# an FSM flow left unfinished is forgotten after this time
FSM_TTL = timedelta(days=7)


class StartupError(RuntimeError):
    """A service the bot cannot work without is unavailable."""

    def __init__(self, failures: list[str]):
        self.failures = failures
        super().__init__(
            "Application startup aborted, unavailable services:\n"
            + "\n".join(f"  - {failure}" for failure in failures)
        )


async def init_application(config: AppConfig) -> None:
    """
    Check the services, then wire the bot and start the scheduler.
    Raises StartupError listing every unavailable service: nothing is
    registered or started in that case.
    """
    setup_logging(config)
    validate_room_length_value(config)

    failures = await check_services(config)
    if failures:
        raise StartupError(failures)

    if not await load_languages_to_redis(config):
        raise StartupError(["Languages: the language files could not be loaded "
                            "(Redis is unavailable or a file is invalid, see the log above)"])

    holder = await instance_lock.acquire()
    if holder:
        raise StartupError([f"Another bot instance ({holder}) works with this Redis database: "
                            f"run one instance only, two would send every draw twice"])

    register_routers(dp)
    register_middlewares(dp)
    scheduler.start()
    allow_late_runs()
    # the draws an outage or a crash interrupted
    await restore_draws()
    schedule_contacts_cleanup()
    schedule_group_cards()
    await schedule_missing_followups()
    monitor.start()
    # a broadcast a restart interrupted goes on
    resume_broadcast()
    # the results of the draws that did not reach their Santas are sent when they write
    await find_waiting_santas()
    logger.info("All services are available, the bot is initialized")


async def check_services(config: AppConfig, telegram_bot: Bot | None = None) -> list[str]:
    """Check PostgreSQL, Redis and Telegram concurrently; return the failures."""
    results = await asyncio.gather(
        _database_failure(config),
        _within_timeout(redis_failure(config), "Redis"),
        _within_timeout(telegram_failure(telegram_bot or bot), "Telegram Bot API"),
    )
    return [failure for failure in results if failure]


async def _database_failure(config: AppConfig) -> str | None:
    db = config.db
    try:
        ok = await asyncio.wait_for(check_database(), SERVICE_CHECK_TIMEOUT)
    except TimeoutError:
        ok = False
    if ok:
        return None
    return (f"PostgreSQL at {db.host}:{db.port or 5432}, database '{db.name}': "
            f"no connection (check DATABASE_* settings and that the database is running)")


async def redis_failure(config: AppConfig) -> str | None:
    redis = config.redis
    try:
        # the client is synchronous: do not block the event loop
        await asyncio.to_thread(get_redis_client().ping)
    except RedisError as e:
        logger.debug("Redis error details", exc_info=e)
        return (f"Redis at {redis.host}:{redis.port}, db {redis.db or 0}: {e} "
                f"(check REDIS_* settings and that Redis is running)")
    logger.info("Redis connection OK")
    return None


async def telegram_failure(telegram_bot: Bot) -> str | None:
    try:
        me = await telegram_bot.get_me()
    except TelegramUnauthorizedError:
        return "Telegram Bot API: TELEGRAM_TOKEN was rejected, take the token from @BotFather"
    except (TelegramNetworkError, TelegramAPIError) as e:
        logger.debug("Telegram error details", exc_info=e)
        return f"Telegram Bot API: {e}"
    logger.info(f"Telegram Bot API OK, the bot is @{me.username}")
    return None


async def _within_timeout(check, service: str) -> str | None:
    try:
        return await asyncio.wait_for(check, SERVICE_CHECK_TIMEOUT)
    except TimeoutError:
        return f"{service}: no answer within {SERVICE_CHECK_TIMEOUT} seconds"


def use_redis_storage(config: AppConfig, dispatcher: Dispatcher = dp,
                      storage: BaseStorage | None = None) -> BaseStorage:
    """
    Keep FSM states in Redis, so that a restart or a deploy does not drop
    the flows users are in. Called by the runtimes after init_application;
    the dispatcher is created with MemoryStorage, which the tests use.
    """
    dispatcher.fsm.storage = storage or RedisStorage(
        create_async_redis(config), state_ttl=FSM_TTL, data_ttl=FSM_TTL)
    logger.info(f"FSM storage: {type(dispatcher.fsm.storage).__name__}")
    return dispatcher.fsm.storage


async def close_storage(dispatcher: Dispatcher = dp) -> None:
    await dispatcher.storage.close()


def stop_scheduler() -> None:
    """
    Stop the scheduler and the health monitor, free the instance lock.
    Safe to call when they were not started (startup failed) or twice.
    """
    if scheduler.running:
        scheduler.shutdown(wait=False)
    monitor.stop()
    instance_lock.release()


async def load_languages_to_redis(config) -> bool:
    """Load language dicts to redis"""
    try:
        await load_language_files_to_redis(
            config.bot.language_folder,
            get_redis_client()
        )
        logger.info("Languages successfully loaded into Redis.")
        return True
    except RedisError as e:
        logger.critical("Redis is unavailable, the language files were not loaded")
        logger.debug("Redis error details", exc_info=e)
        return False
    except ValidationError as e:
        logger.critical(f"A language file does not match TranslationMainSchema: {e}")
        return False
