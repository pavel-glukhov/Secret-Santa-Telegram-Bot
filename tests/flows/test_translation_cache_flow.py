"""The bot keeps answering in the user's language when Redis lost the dictionaries."""
from tests.factories import make_user

USER = 1001


async def test_menu_works_after_redis_lost_the_dictionaries(tg, session, redis_server):
    await make_user(session, USER, language="eng")
    import app.core.redis as app_redis
    app_redis.get_redis_client().delete("lang_eng", "lang_ru", "lang_uk", "lang_kaz", "list_languages")

    await tg.click(USER, "menu_user_profile")
    assert "profile_edit" in tg.callback_data(USER)
    await tg.click(USER, "profile_language")
    assert "slct_lang_eng_f_profile_edit" in tg.callback_data(USER)
