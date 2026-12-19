"""The global error handler and the automatic answer to every button press."""
import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.methods import AnswerCallbackQuery, EditMessageText, SendMessage
from aiogram.types import ErrorEvent, Update

import app.bot.handlers.errors as errors
from app.bot.states.profiles_states import ChangeUserName
from app.core.database.repo.rooms import RoomRepo
from app.core.database.repo.users import UserRepo
from tests.factories import make_room, make_user

USER = 1001
ROOM = 345679
UNEXPECTED = "😔 Something went wrong. The current action was cancelled, please try again from the menu."


def _boom(*args, **kwargs):
    raise RuntimeError("boom")


def _answers(tg) -> list[str]:
    return [r.callback_query_id for r in tg.api.requests if isinstance(r, AnswerCallbackQuery)]


def _update(user_id: int) -> Update:
    return Update.model_validate({"update_id": 1, "message": {
        "message_id": 1, "date": 0, "chat": {"id": user_id, "type": "private"},
        "from": {"id": user_id, "is_bot": False, "first_name": "A"}, "text": "x"}})


# --- unexpected errors ----------------------------------------------------------

@pytest.mark.bot_errors_expected
async def test_error_in_message_handler_is_reported_and_state_reset(tg, session, monkeypatch, bot_errors):
    await make_user(session, USER, language="eng")
    await tg.click(USER, "profile_edit_name")
    await tg.send(USER, "Ivan")
    assert await tg.state(USER) == ChangeUserName.waiting_for_last_name.state

    monkeypatch.setattr(UserRepo, "update_user", _boom)
    await tg.send(USER, "Petrov")

    assert tg.last_text(USER) == UNEXPECTED
    assert tg.callback_data(USER) == ["root_menu"]
    assert await tg.state(USER) is None
    assert len(bot_errors) == 1 and "boom" in str(bot_errors[0].exc_info[1])


@pytest.mark.bot_errors_expected
async def test_failed_button_is_still_answered(tg, session, monkeypatch):
    await make_user(session, USER, language="eng")
    await make_room(session, owner_id=USER, number=ROOM)
    monkeypatch.setattr(RoomRepo, "get", _boom)

    await tg.click(USER, f"room_menu_{ROOM}")
    assert len(_answers(tg)) == 1
    assert tg.last_text(USER) == UNEXPECTED


@pytest.mark.bot_errors_expected
async def test_error_text_falls_back_to_english_when_translations_fail(tg, session, monkeypatch):
    await make_user(session, USER, language="ru")
    monkeypatch.setattr(UserRepo, "get_user_language", _boom)
    await errors.handle_error(ErrorEvent(update=_update(USER), exception=RuntimeError("db down")), tg.bot)
    assert tg.last_text(USER) == errors.FALLBACK_TEXT


@pytest.mark.bot_errors_expected
async def test_error_text_is_in_user_language(tg, session):
    await make_user(session, USER, language="ru")
    await errors.handle_error(ErrorEvent(update=_update(USER), exception=RuntimeError("x")), tg.bot)
    assert tg.last_text(USER).startswith("😔 Что-то пошло не так.")


# --- harmless Telegram answers -----------------------------------------------------

async def test_message_not_modified_is_ignored(tg, session):
    await make_user(session, USER, language="eng")
    error = TelegramBadRequest(method=EditMessageText(text="x"),
                               message="Bad Request: message is not modified: specified new message content "
                                       "and reply markup are exactly the same")
    assert await errors.handle_error(ErrorEvent(update=_update(USER), exception=error), tg.bot) is True
    assert tg.messages(USER) == []


async def test_user_who_blocked_the_bot_gets_nothing(tg, session):
    await make_user(session, USER, language="eng")
    error = TelegramForbiddenError(method=SendMessage(chat_id=USER, text="x"),
                                   message="Forbidden: bot was blocked by the user")
    assert await errors.handle_error(ErrorEvent(update=_update(USER), exception=error), tg.bot) is True
    assert tg.messages(USER) == []


# --- every button press is answered once ----------------------------------------------

async def test_every_button_press_is_answered_exactly_once(tg, session):
    await make_user(session, USER, language="eng")
    await make_room(session, owner_id=USER, number=ROOM)
    presses = ["root_menu", "menu_user_profile", f"room_menu_{ROOM}", f"room_change-game-dt_{ROOM}",
               "ignore", "room_menu_999999", "unknown_button", "cal_time_0900_1200"]
    for data in presses:
        await tg.click(USER, data)

    answers = _answers(tg)
    assert len(answers) == len(presses)
    assert len(set(answers)) == len(presses), "a callback query was answered twice"
