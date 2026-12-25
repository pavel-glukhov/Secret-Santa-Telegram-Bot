"""Application startup when a dependency is down."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from aiogram.exceptions import TelegramNetworkError

import app.core.app_init as app_init
import app.runtimes.polling as polling


@pytest.fixture
def broken_db(monkeypatch):
    monkeypatch.setattr(app_init, "setup_logging", lambda cfg: None)
    monkeypatch.setattr(polling, "setup_logging", lambda cfg: None)
    monkeypatch.setattr(app_init, "load_languages_to_redis", AsyncMock(return_value=True))
    monkeypatch.setattr(app_init, "check_database", AsyncMock(return_value=False))
    start_polling = AsyncMock()
    monkeypatch.setattr(polling.dp, "start_polling", start_polling)
    monkeypatch.setattr(polling.bot, "delete_webhook", AsyncMock())
    return start_polling


async def test_polling_does_not_start_without_database(broken_db):
    """With PostgreSQL down the bot must not start polling with no handlers registered."""
    app = polling.PollingApp()
    try:
        await asyncio.wait_for(app.start(), timeout=1)
    except (TimeoutError, SystemExit, Exception):  # noqa: BLE001
        pass
    finally:
        if app._polling_task:
            app._polling_task.cancel()
    assert broken_db.await_count == 0


@pytest.fixture
def started(monkeypatch):
    """The startup passes; what the shutdown does is recorded."""
    monkeypatch.setattr(polling, "setup_logging", lambda cfg: None)
    monkeypatch.setattr(polling, "init_application", AsyncMock())
    monkeypatch.setattr(polling, "use_redis_storage", lambda cfg: None)
    monkeypatch.setattr(polling.bot, "delete_webhook", AsyncMock())
    shutdown = SimpleNamespace(scheduler=Mock(), storage=AsyncMock(), session=AsyncMock())
    monkeypatch.setattr(polling, "stop_scheduler", shutdown.scheduler)
    monkeypatch.setattr(polling, "close_storage", shutdown.storage)
    monkeypatch.setattr(polling.bot.session, "close", shutdown.session)
    return shutdown


async def test_a_stop_signal_shuts_the_application_down(started, monkeypatch):
    async def polls_until_cancelled(*args, **kwargs):
        await asyncio.Event().wait()

    start_polling = AsyncMock(side_effect=polls_until_cancelled)
    monkeypatch.setattr(polling.dp, "start_polling", start_polling)
    app = polling.PollingApp()
    running = asyncio.create_task(app.start())
    await asyncio.sleep(0.05)
    assert not running.done(), "the bot polls until it is stopped"

    app.stop()
    await asyncio.wait_for(running, timeout=1)

    # aiogram's handlers would take SIGTERM away from PollingApp.stop
    assert start_polling.await_args.kwargs.get("handle_signals") is False
    # nor may aiogram close the session: the broadcast is paused first, its message on the way is not cut off
    assert start_polling.await_args.kwargs.get("close_bot_session") is False
    started.scheduler.assert_called_once()
    started.storage.assert_awaited_once()


async def test_polling_that_ends_by_itself_shuts_the_application_down(started, monkeypatch):
    monkeypatch.setattr(polling.dp, "start_polling", AsyncMock(return_value=None))
    await asyncio.wait_for(polling.PollingApp().start(), timeout=1)
    started.scheduler.assert_called_once()


async def test_main_stops_the_scheduler_once(started, monkeypatch):
    """A second shutdown of a stopping AsyncIOScheduler raises SchedulerNotRunningError."""
    monkeypatch.setattr(polling.dp, "start_polling", AsyncMock(return_value=None))
    assert await asyncio.wait_for(polling.main(), timeout=1) == 0
    started.scheduler.assert_called_once()


async def test_main_frees_the_lock_after_a_failure_past_the_startup(started, monkeypatch):
    monkeypatch.setattr(polling.bot, "delete_webhook", AsyncMock(side_effect=RuntimeError("boom")))
    assert await asyncio.wait_for(polling.main(), timeout=1) == 1
    started.scheduler.assert_called_once()


@pytest.mark.parametrize("error", [RuntimeError("boom"), TelegramNetworkError(method=Mock(), message="down")])
async def test_main_closes_the_connections_after_a_failure_past_the_startup(started, monkeypatch, error):
    """Otherwise aiohttp warns about an unclosed client session on exit."""
    monkeypatch.setattr(polling.bot, "delete_webhook", AsyncMock(side_effect=error))
    assert await asyncio.wait_for(polling.main(), timeout=1) == 1
    started.storage.assert_awaited_once()
    started.session.assert_awaited_once()
