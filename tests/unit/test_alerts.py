"""CRITICAL log records reach the administrator chat, once per throttle period."""
import logging
import urllib.parse
from dataclasses import replace

import pytest

from app.core import alerts
from app.core.alerts import TelegramAlertHandler, install_alert_handler
from app.core.config.app_config import load_config


@pytest.fixture
def sent(monkeypatch):
    requests = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return b"{}"

    def urlopen(request, timeout):
        requests.append((request.full_url, urllib.parse.parse_qs(request.data.decode())))
        return Response()

    monkeypatch.setattr(alerts.urllib.request, "urlopen", urlopen)
    return requests


@pytest.fixture
def logger(tmp_path):
    log = logging.getLogger("test.alerts")
    log.propagate = False
    handler = TelegramAlertHandler("TOKEN", "42", throttle_dir=str(tmp_path))
    log.addHandler(handler)
    yield log
    log.removeHandler(handler)


def test_critical_is_sent_to_the_admin_chat(sent, logger):
    logger.critical("Startup aborted: Redis unavailable")
    assert len(sent) == 1
    url, data = sent[0]
    assert url == "https://api.telegram.org/botTOKEN/sendMessage"
    assert data["chat_id"] == ["42"] and "Redis unavailable" in data["text"][0]


def test_same_alert_is_not_repeated_within_the_throttle_period(sent, logger):
    for _ in range(3):  # e.g. the container restarts in a loop
        logger.critical("Startup aborted: Redis unavailable")
    logger.critical("Another problem")
    assert len(sent) == 2


def test_errors_below_critical_are_not_sent(sent, logger):
    logger.error("something")
    assert sent == []


def test_failed_delivery_does_not_raise(monkeypatch, logger):
    def urlopen(request, timeout):
        raise OSError("network down")
    monkeypatch.setattr(alerts.urllib.request, "urlopen", urlopen)
    logger.critical("Startup aborted")


def test_alerts_are_off_without_admin_chat():
    log = logging.getLogger("test.alerts.install")
    assert install_alert_handler("TOKEN", None, log) is None
    assert install_alert_handler("TOKEN", "42", log) is not None
    install_alert_handler("TOKEN", "42", log)
    assert sum(isinstance(h, TelegramAlertHandler) for h in log.handlers) == 1, "installed twice"
    install_alert_handler("TOKEN", None, log)
    assert not log.handlers


def test_admin_chat_is_read_from_telegram_chat_id(monkeypatch):
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "777")
    load_config.cache_clear()
    try:
        assert load_config().bot.admin_chat_id == "777"
    finally:
        monkeypatch.delenv("TELEGRAM_CHAT_ID")
        load_config.cache_clear()
    assert replace(load_config().bot).admin_chat_id is None


def test_alerts_of_a_test_environment_bot_use_the_test_api(sent, tmp_path):
    log = logging.getLogger("test.alerts.test_server")
    log.propagate = False
    handler = TelegramAlertHandler("TOKEN", "42", throttle_dir=str(tmp_path), test_server=True)
    log.addHandler(handler)
    try:
        log.critical("Startup aborted")
    finally:
        log.removeHandler(handler)
    assert sent[0][0] == "https://api.telegram.org/botTOKEN/test/sendMessage"


@pytest.mark.parametrize("value, expected", [("true", True), ("1", True), ("false", False), ("", False)])
def test_test_server_is_read_from_telegram_test_server(monkeypatch, value, expected):
    monkeypatch.setenv("TELEGRAM_TEST_SERVER", value)
    load_config.cache_clear()
    try:
        assert load_config().bot.test_server is expected
    finally:
        monkeypatch.delenv("TELEGRAM_TEST_SERVER")
        load_config.cache_clear()


def test_alerts_use_another_bot_api_server(sent, tmp_path):
    handler = TelegramAlertHandler("TOKEN", "42", throttle_dir=str(tmp_path), api_server="http://telegram:8081")
    handler.emit(logging.LogRecord("x", logging.CRITICAL, __file__, 1, "Startup aborted", None, None))
    assert sent[0][0] == "http://telegram:8081/botTOKEN/sendMessage"


def test_bot_uses_another_bot_api_server(monkeypatch):
    from app.bot import loader
    monkeypatch.setattr(loader.config, "bot", replace(loader.config.bot, api_server="http://telegram:8081"))
    session = loader.telegram_session()
    assert session.api.api_url("TOKEN", "getMe") == "http://telegram:8081/botTOKEN/getMe"
