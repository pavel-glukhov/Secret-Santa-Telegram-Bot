"""Bot language for users who have not chosen one explicitly."""
import pytest

from app.bot.languages.loader import resolve_language
from tests.factories import get_user, make_user

USER = 1001


def _from(language_code=None):
    data = {"id": USER, "is_bot": False, "first_name": "Ann"}
    if language_code:
        data["language_code"] = language_code
    return data


@pytest.mark.parametrize("code, expected", [
    ("en", "eng"), ("en-US", "eng"), ("ru", "ru"), ("uk", "uk"), ("kk", "kaz"),
    ("de", "eng"), (None, "eng"), ("", "eng"),
])
def test_resolve_language(code, expected):
    assert resolve_language(code) == expected


async def test_new_user_language_is_taken_from_telegram_and_saved(tg, session):
    """Until the user picks a language on the selection screen, the Telegram one is used."""
    await tg.send(USER, "/start", **{"from": _from("en-GB")})
    assert (await get_user(session, USER)).language == "eng"
    assert any(d.startswith("slct_lang_") for d in tg.callback_data(USER))

    await tg.click(USER, "root_menu")
    assert "Join" in " ".join(tg.buttons(USER)), "menu must be in English"


async def test_new_user_with_unsupported_language_gets_default(tg, session):
    await tg.send(USER, "/start", **{"from": _from("de")})
    assert (await get_user(session, USER)).language == "eng"


async def test_chosen_language_is_not_overwritten_by_telegram_language(tg, session):
    await make_user(session, USER, language="kaz")
    await tg.send(USER, "/start", **{"from": _from("en")})
    assert (await get_user(session, USER)).language == "kaz"


async def test_existing_user_without_language_gets_it_saved(tg, session):
    await make_user(session, USER, language=None)
    await tg.send(USER, "/start", **{"from": _from("uk")})
    assert (await get_user(session, USER)).language == "uk"
