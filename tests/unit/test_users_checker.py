"""The check before the draw: temporary troubles of Telegram do not leave a player out."""
import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError, TelegramRetryAfter, TelegramServerError

from app.bot.communication import users_checker
from app.bot.communication.users_checker import MAX_ATTEMPTS, TelegramUnavailable, checking_user_is_active

USER = 42


def _telegram(monkeypatch, answers: list, me: Exception | None = None):
    """
    bot.send_chat_action answers in turn: an exception is raised, anything else is success.
    me: the error of getMe, which tells whether Telegram answers at all.
    """
    calls, sleeps = [], []

    async def send_chat_action(user_id, action):
        calls.append(user_id)
        answer = answers.pop(0) if answers else True
        if isinstance(answer, Exception):
            raise answer
        return True

    async def get_me(**kwargs):
        if me is not None:
            raise me

    async def sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(users_checker.bot, "send_chat_action", send_chat_action)
    monkeypatch.setattr(users_checker.bot, "get_me", get_me)
    monkeypatch.setattr(users_checker, "sleep", sleep)
    return calls, sleeps


def _server_error():
    return TelegramServerError(method=None, message="Internal Server Error")


async def test_a_server_error_is_retried(monkeypatch):
    calls, sleeps = _telegram(monkeypatch, [_server_error()])

    assert await checking_user_is_active(USER, session=None)
    assert len(calls) == 2
    assert sleeps == [2]


async def test_a_broken_connection_is_retried(monkeypatch):
    """aiogram raises its own TelegramNetworkError, not aiohttp's ClientError."""
    calls, sleeps = _telegram(monkeypatch, [TelegramNetworkError(method=None, message="ServerDisconnectedError")])

    assert await checking_user_is_active(USER, session=None)
    assert len(calls) == 2
    assert sleeps == [2]


async def test_a_server_error_every_time_gives_up_after_the_attempts(monkeypatch):
    calls, _ = _telegram(monkeypatch, [_server_error() for _ in range(MAX_ATTEMPTS)])

    assert not await checking_user_is_active(USER, session=None)
    assert len(calls) == MAX_ATTEMPTS


async def test_without_a_connection_nothing_is_said_about_the_user(monkeypatch):
    def broken():
        return TelegramNetworkError(method=None, message="ClientConnectorError")

    _telegram(monkeypatch, [broken() for _ in range(MAX_ATTEMPTS)], me=broken())
    with pytest.raises(TelegramUnavailable):
        await checking_user_is_active(USER, session=None)


async def test_a_flood_limit_is_waited_out(monkeypatch):
    calls, sleeps = _telegram(monkeypatch, [TelegramRetryAfter(method=None, message="Too Many Requests",
                                                               retry_after=3)])

    assert await checking_user_is_active(USER, session=None)
    assert len(calls) == 2
    assert sleeps == [3]


async def test_a_chat_that_does_not_exist_is_not_retried(monkeypatch):
    calls, sleeps = _telegram(monkeypatch, [TelegramBadRequest(method=None, message="Bad Request: chat not found")])

    assert not await checking_user_is_active(USER, session=None)
    assert len(calls) == 1
    assert sleeps == []
