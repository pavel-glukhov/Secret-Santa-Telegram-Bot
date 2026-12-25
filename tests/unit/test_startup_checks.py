"""
Startup: every required service is checked, a failure stops the process
with one message naming each unavailable service. Webhook and config details.
"""
import asyncio
import logging
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from aiogram.exceptions import TelegramUnauthorizedError
from aiogram.methods import GetMe
from fastapi import FastAPI
from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisConnectionError

import app.core.app_init as app_init
import app.runtimes.polling as polling
import app.runtimes.webhook as webhook
import app.web.routers.webhooks as webhooks
from app.bot.loader import dp
from app.core.config.app_config import load_config
from app.core.redis import create_redis_pool
from app.core.scheduler import create_job_stores
from app.web.register_routers import register_fastapi_routers

UPDATE = {"update_id": 1, "message": {
    "message_id": 1, "date": 0, "chat": {"id": 1, "type": "private"},
    "from": {"id": 1, "is_bot": False, "first_name": "A"}, "text": "/start"}}


def _bot(get_me):
    return SimpleNamespace(get_me=get_me)


def _redis(ping):
    return lambda: SimpleNamespace(ping=ping)


def _refused():
    raise RedisConnectionError("Connection refused")


@pytest.fixture
def healthy(monkeypatch):
    """All services answer; wiring functions are recorded instead of run."""
    monkeypatch.setattr(app_init, "setup_logging", lambda cfg: None)
    monkeypatch.setattr(app_init, "check_database", AsyncMock(return_value=True))
    monkeypatch.setattr(app_init, "get_redis_client", _redis(lambda: True))
    monkeypatch.setattr(app_init, "bot", _bot(AsyncMock(return_value=SimpleNamespace(username="santa"))))
    monkeypatch.setattr(app_init, "load_languages_to_redis", AsyncMock(return_value=True))
    wiring = SimpleNamespace(routers=Mock(), middlewares=Mock(), scheduler=Mock(), monitor=Mock(),
                             lock=Mock(acquire=AsyncMock(return_value=None)), resume_broadcast=Mock(),
                             find_waiting_santas=AsyncMock(), restore_draws=AsyncMock(), schedule_contacts_cleanup=Mock(), schedule_group_cards=Mock(),
                             schedule_missing_followups=AsyncMock())
    monkeypatch.setattr(app_init, "register_routers", wiring.routers)
    monkeypatch.setattr(app_init, "register_middlewares", wiring.middlewares)
    monkeypatch.setattr(app_init, "scheduler", wiring.scheduler)
    monkeypatch.setattr(app_init, "monitor", wiring.monitor)
    monkeypatch.setattr(app_init, "instance_lock", wiring.lock)
    monkeypatch.setattr(app_init, "resume_broadcast", wiring.resume_broadcast)
    monkeypatch.setattr(app_init, "find_waiting_santas", wiring.find_waiting_santas)
    monkeypatch.setattr(app_init, "restore_draws", wiring.restore_draws)
    monkeypatch.setattr(app_init, "schedule_group_cards", wiring.schedule_group_cards)
    monkeypatch.setattr(app_init, "schedule_contacts_cleanup", wiring.schedule_contacts_cleanup)
    monkeypatch.setattr(app_init, "schedule_missing_followups", wiring.schedule_missing_followups)
    return wiring


async def test_every_unavailable_service_is_reported_at_once(monkeypatch):
    monkeypatch.setattr(app_init, "check_database", AsyncMock(return_value=False))
    monkeypatch.setattr(app_init, "get_redis_client", _redis(_refused))
    unauthorized = TelegramUnauthorizedError(method=GetMe(), message="Unauthorized")
    failures = await app_init.check_services(load_config(), telegram_bot=_bot(AsyncMock(side_effect=unauthorized)))

    assert len(failures) == 3
    postgres, redis, telegram = failures
    assert "PostgreSQL" in postgres and "db.invalid:5433" in postgres
    assert "Redis" in redis and "redis.invalid:6379" in redis and "Connection refused" in redis
    assert "TELEGRAM_TOKEN" in telegram


async def test_all_services_available(healthy):
    assert await app_init.check_services(load_config(), telegram_bot=app_init.bot) == []


async def test_hanging_service_is_reported_after_timeout(healthy, monkeypatch):
    monkeypatch.setattr(app_init, "SERVICE_CHECK_TIMEOUT", 0.05)

    async def never_answers():
        await asyncio.sleep(10)

    failures = await app_init.check_services(load_config(), telegram_bot=_bot(never_answers))
    assert failures == ["Telegram Bot API: no answer within 0.05 seconds"]


async def test_hanging_database_is_reported_after_timeout(healthy, monkeypatch):
    monkeypatch.setattr(app_init, "SERVICE_CHECK_TIMEOUT", 0.05)

    async def never_answers():
        await asyncio.sleep(10)

    monkeypatch.setattr(app_init, "check_database", never_answers)
    failures = await app_init.check_services(load_config(), telegram_bot=app_init.bot)
    assert len(failures) == 1 and "PostgreSQL" in failures[0]


async def test_nothing_is_wired_when_a_service_is_down(healthy, monkeypatch):
    monkeypatch.setattr(app_init, "get_redis_client", _redis(_refused))
    with pytest.raises(app_init.StartupError) as error:
        await app_init.init_application(load_config())
    assert "Redis" in str(error.value)
    healthy.routers.assert_not_called()
    healthy.middlewares.assert_not_called()
    healthy.scheduler.start.assert_not_called()


async def test_bot_is_wired_when_all_services_are_up(healthy):
    await app_init.init_application(load_config())
    healthy.routers.assert_called_once()
    healthy.middlewares.assert_called_once()
    healthy.scheduler.start.assert_called_once()
    healthy.monitor.start.assert_called_once()
    healthy.resume_broadcast.assert_called_once()
    healthy.find_waiting_santas.assert_awaited_once()
    healthy.restore_draws.assert_awaited_once()
    healthy.schedule_contacts_cleanup.assert_called_once()
    healthy.schedule_group_cards.assert_called_once()
    healthy.schedule_missing_followups.assert_awaited_once()


async def test_second_instance_does_not_start(healthy):
    healthy.lock.acquire.return_value = "santa-host:1"
    with pytest.raises(app_init.StartupError) as error:
        await app_init.init_application(load_config())
    assert "santa-host:1" in str(error.value)
    healthy.routers.assert_not_called()
    healthy.scheduler.start.assert_not_called()
    healthy.monitor.start.assert_not_called()


async def test_polling_exits_with_code_1_and_names_the_service(monkeypatch, caplog):
    monkeypatch.setattr(polling, "setup_logging", lambda cfg: None)
    monkeypatch.setattr(polling, "init_application",
                        AsyncMock(side_effect=app_init.StartupError(["Redis at redis:6379: refused"])))
    start_polling = AsyncMock()
    monkeypatch.setattr(polling.dp, "start_polling", start_polling)
    monkeypatch.setattr(polling.bot.session, "close", AsyncMock())

    with caplog.at_level(logging.CRITICAL):
        assert await polling.main() == 1
    assert "Redis at redis:6379: refused" in caplog.text
    assert start_polling.await_count == 0


async def test_webhook_server_does_not_start_when_a_service_is_down(monkeypatch):
    monkeypatch.setattr(webhook, "init_application",
                        AsyncMock(side_effect=app_init.StartupError(["PostgreSQL: no connection"])))
    set_webhook = AsyncMock()
    monkeypatch.setattr(webhook.bot, "set_webhook", set_webhook)
    with pytest.raises(app_init.StartupError):
        await webhook.on_startup()
    assert set_webhook.await_count == 0


async def test_webhook_is_set_with_secret(monkeypatch):
    config = load_config()
    config = replace(config, web=replace(config.web, webhook_secret="s3cret"))
    set_webhook = AsyncMock()
    monkeypatch.setattr(webhook.bot, "set_webhook", set_webhook)
    await webhook.setup_webhook(config)
    set_webhook.assert_awaited_once_with(
        url=f"https://santa.example.com/bot/{config.bot.token}", secret_token="s3cret")


def test_stopping_scheduler_that_never_started():
    app_init.stop_scheduler()


def test_production_webhook_app_has_no_debug_and_no_docs():
    app = webhook.create_app()
    assert app.debug is False
    assert app.docs_url is None and app.redoc_url is None and app.openapi_url is None


def test_webhook_app_starts_and_stops_the_application(monkeypatch):
    startup, shutdown = AsyncMock(), AsyncMock()
    monkeypatch.setattr(webhook, "on_startup", startup)
    monkeypatch.setattr(webhook, "on_shutdown", shutdown)

    with TestClient(webhook.create_app()):
        assert startup.await_count == 1 and shutdown.await_count == 0
    assert shutdown.await_count == 1


def test_webhook_app_does_not_start_when_the_startup_fails(monkeypatch):
    shutdown = AsyncMock()
    monkeypatch.setattr(webhook, "on_startup",
                        AsyncMock(side_effect=app_init.StartupError(["Redis: refused"])))
    monkeypatch.setattr(webhook, "on_shutdown", shutdown)

    with pytest.raises(app_init.StartupError):
        with TestClient(webhook.create_app()):
            pass
    assert shutdown.await_count == 0


@pytest.fixture
def client(monkeypatch):
    feed = AsyncMock()
    monkeypatch.setattr(dp, "feed_webhook_update", feed)
    app = FastAPI()
    register_fastapi_routers(app)
    with TestClient(app, raise_server_exceptions=False) as c:
        c.feed = feed
        yield c


@pytest.fixture
def secret(monkeypatch):
    config = load_config()
    monkeypatch.setattr(webhooks, "load_config",
                        lambda: replace(config, web=replace(config.web, webhook_secret="s3cret")))
    return "s3cret"


def test_webhook_secret_is_required_when_configured(client, secret):
    path = f"/bot/{load_config().bot.token}"
    assert client.post(path, json=UPDATE).status_code == 403
    assert client.post(path, json=UPDATE,
                       headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"}).status_code == 403
    assert client.feed.await_count == 0

    response = client.post(path, json=UPDATE, headers={"X-Telegram-Bot-Api-Secret-Token": secret})
    assert response.status_code == 200
    assert client.feed.await_count == 1


def test_malformed_update_is_rejected_with_400(client):
    path = f"/bot/{load_config().bot.token}"
    assert client.post(path, content=b"not json").status_code == 400
    assert client.post(path, json={"update_id": "x"}).status_code == 400
    assert client.feed.await_count == 0


def test_register_webhook_command_uses_the_served_path(monkeypatch):
    import manage
    post = Mock(return_value=Mock(json=lambda: {"result": True, "description": "ok"}))
    monkeypatch.setattr(manage.requests, "post", post)
    manage.register_webhook()
    assert post.call_args.kwargs["data"]["url"] == f"https://santa.example.com/bot/{load_config().bot.token}"


def test_redis_db_setting_is_used_by_pool_and_job_store():
    config = load_config()
    config = replace(config, redis=replace(config.redis, db="3"))
    assert create_redis_pool(config).connection_kwargs["db"] == 3
    assert create_job_stores(config)["default"].redis.connection_pool.connection_kwargs["db"] == 3
