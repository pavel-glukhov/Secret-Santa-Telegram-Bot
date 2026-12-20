"""Language callbacks come from the client: only available languages are stored."""
from tests.factories import get_user, make_user

USER = 1001


async def test_unknown_language_is_not_stored(tg, session):
    await make_user(session, USER, language="eng")
    await tg.click(USER, "slct_lang_xx")
    assert (await get_user(session, USER)).language == "eng"


async def test_malformed_language_callback_changes_nothing(tg, session):
    await make_user(session, USER, language="eng")
    await tg.click(USER, "slct_lang_")
    await tg.click(USER, "slct_lang_ru_f_somewhere_else")
    assert (await get_user(session, USER)).language == "eng"


async def test_language_from_profile_returns_to_profile(tg, session):
    await make_user(session, USER, language="eng")
    await tg.click(USER, "profile_language")
    await tg.click(USER, "slct_lang_ru_f_profile_edit")
    assert (await get_user(session, USER)).language == "ru"
    assert tg.callback_data(USER) == ["profile_edit"]
