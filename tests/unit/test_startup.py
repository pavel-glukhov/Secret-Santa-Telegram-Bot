"""Application startup when a dependency is down."""
import asyncio
from unittest.mock import AsyncMock

import pytest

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
    except (asyncio.TimeoutError, SystemExit, Exception):  # noqa: BLE001
        pass
    finally:
        if app._polling_task:
            app._polling_task.cancel()
    assert broken_db.await_count == 0
