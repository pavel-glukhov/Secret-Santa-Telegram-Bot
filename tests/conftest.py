"""
Test environment.

Everything external is replaced in-process, the application code is used as is:

* PostgreSQL -> with TEST_POSTGRES_URL a real one (its schema "public" is dropped
  for every test: scripts/postgres_tests.py starts a temporary server);
  otherwise a SQLite file per test (foreign keys ON, VARCHAR(n) limits are
  enforced with triggers, the same way PostgreSQL rejects too long values).
  The real ``app.core.database.sessions.get_session`` is used, only its engine
  is swapped.
* Redis -> fakeredis (languages, APScheduler ``RedisJobStore``).
* Telegram -> ``tests.fake_telegram.FakeTelegramSession`` attached to the real
  ``app.bot.loader.bot``; updates go through the real ``app.bot.loader.dp``
  with the real routers and middlewares.
"""
import os

from cryptography.fernet import Fernet

TEST_ENV = {
    "TELEGRAM_TOKEN": "123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw0",
    "TELEGRAM_LOGIN": "santa_test_bot",
    "SUPPORT_ACCOUNT": "support_account",
    "ENCRYPT_SECRET_KEY": Fernet.generate_key().decode(),
    "ROOM_NUMBER_LENGTH": "6",
    "USER_ROOMS_LIMIT": "3",
    "DATABASE_NAME": "santa",
    "DATABASE_USER": "santa",
    "DATABASE_PASSWORD": "santa",
    "DATABASE_HOST": "db.invalid",
    "DATABASE_PORT": "5433",
    "POOL_SIZE": "5",
    "MAX_OVERFLOW": "10",
    "REDIS_DB": "0",
    "REDIS_HOST": "redis.invalid",
    "REDIS_PORT": "6379",
    "REDIS_PASSWORD": "",
    "DOMAIN_NAME": "santa.example.com",
}
os.environ.update(TEST_ENV)
POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL")

import fakeredis  # noqa: E402
import pytest  # noqa: E402
import redis  # noqa: E402
from apscheduler.jobstores.redis import RedisJobStore  # noqa: E402
from sqlalchemy import String, event  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

import app.core.redis as app_redis  # noqa: E402
from app.bot.communication import telegram_messaging  # noqa: E402
from app.bot.languages.loader import load_language_files_to_redis  # noqa: E402
from app.bot.loader import bot, dp  # noqa: E402
from app.bot.register_middlewares import register_middlewares  # noqa: E402
from app.bot.register_routers import register_routers  # noqa: E402
from app.core.config.app_config import load_config  # noqa: E402
from app.core.database import sessions  # noqa: E402
from app.core.database.models import Base  # noqa: E402
from app.core.scheduler import scheduler  # noqa: E402
from tests.fake_telegram import FakeTelegramSession, TgClient  # noqa: E402


@pytest.fixture(autouse=True)
def unpaced_sending(monkeypatch):
    """Tests do not wait for the send limiter; its own tests set an interval."""
    monkeypatch.setattr(telegram_messaging, "limiter", telegram_messaging.RateLimiter(interval=0))


@pytest.fixture(scope="session", autouse=True)
def wired_dispatcher():
    """Wire the production dispatcher once, exactly like app_init does."""
    register_routers(dp)
    register_middlewares(dp)
    yield dp


def _create_varchar_triggers(sync_conn) -> None:
    for table in Base.metadata.sorted_tables:
        for column in table.columns:
            if isinstance(column.type, String) and column.type.length:
                n = column.type.length
                for op in ("INSERT", "UPDATE"):
                    sync_conn.exec_driver_sql(
                        f"CREATE TRIGGER len_{table.name}_{column.name}_{op.lower()} "
                        f"BEFORE {op} ON {table.name} "
                        f"WHEN length(NEW.{column.name}) > {n} "
                        f"BEGIN SELECT RAISE(ABORT, 'value too long for type character varying({n})'); END;"
                    )


async def _postgres_engine():
    """An empty schema for every test; NullPool: each test has its own event loop."""
    engine = create_async_engine(POSTGRES_URL, poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.exec_driver_sql("DROP SCHEMA public CASCADE")
        await conn.exec_driver_sql("CREATE SCHEMA public")
        await conn.run_sync(Base.metadata.create_all)
    return engine


async def _sqlite_engine(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'santa.db'}")

    @event.listens_for(engine.sync_engine, "connect")
    def _fk_on(dbapi_conn, _):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_create_varchar_triggers)
    return engine


@pytest.fixture
async def db_engine(tmp_path):
    engine = await _postgres_engine() if POSTGRES_URL else await _sqlite_engine(tmp_path)
    original = sessions.engine
    sessions.engine = engine
    sessions.create_session_factory.cache_clear()
    yield engine
    sessions.engine = original
    sessions.create_session_factory.cache_clear()
    await engine.dispose()


@pytest.fixture
def session_maker(db_engine):
    return async_sessionmaker(db_engine, expire_on_commit=False)


@pytest.fixture
async def session(session_maker):
    async with session_maker() as s:
        yield s


@pytest.fixture
async def redis_server():
    server = fakeredis.FakeServer()
    original = app_redis.pool
    app_redis.pool = redis.ConnectionPool(
        connection_class=fakeredis.FakeRedisConnection, server=server,
        decode_responses=True, encoding="utf-8")
    await load_language_files_to_redis(load_config().bot.language_folder, app_redis.get_redis_client())
    yield server
    app_redis.pool = original


@pytest.fixture
async def running_scheduler(redis_server):
    """The production scheduler with a RedisJobStore on fakeredis, started paused."""
    store = RedisJobStore()
    store.redis = fakeredis.FakeRedis(server=redis_server)
    scheduler._jobstores["default"] = store
    scheduler._eventloop = None
    scheduler.start(paused=True)
    yield scheduler
    scheduler.shutdown(wait=False)


@pytest.fixture
async def tg(db_engine, redis_server, running_scheduler):
    api = FakeTelegramSession(bot_user_id=bot.id)
    original_session = bot.session
    bot.session = api
    dp.storage.storage.clear()
    client = TgClient(dp=dp, bot=bot, api=api)
    yield client
    bot.session = original_session
    dp.storage.storage.clear()
    if api.violations:
        pytest.fail("Bot sent texts with unformatted placeholders:\n" + "\n".join(api.violations))
