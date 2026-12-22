"""/start, main menu, deep links, /about, cancel."""
from pathlib import Path

from app import __version__
from tests.factories import get_user, make_room, make_user

USER = 1001


LANGUAGES = ("eng", "ru", "kaz", "uk")


async def test_first_start_creates_user_and_offers_language_selection(tg, session):
    """Agreed behaviour: a new user chooses the language first."""
    tg.user(USER, first_name="Ann", username="ann", last_name="Lee")
    await tg.send(USER, "/start")

    user = await get_user(session, USER)
    assert user is not None
    assert (user.username, user.first_name, user.last_name) == ("ann", "Ann", "Lee")
    assert user.is_active
    assert {f"slct_lang_{code}" for code in LANGUAGES} <= set(tg.callback_data(USER))
    assert await tg.state(USER) is None


async def test_after_choosing_language_new_user_gets_main_menu(tg, session):
    await tg.send(USER, "/start")
    await tg.click(USER, "slct_lang_eng")
    assert (await get_user(session, USER)).language == "eng"
    assert tg.callback_data(USER) == ["root_menu"]

    await tg.click(USER, "root_menu")
    data = tg.callback_data(USER)
    assert "menu_join_room" in data
    assert "menu_create_new_room" in data
    assert "menu_user_profile" in data


async def test_start_of_existing_user_shows_main_menu(tg, session):
    await make_user(session, USER, language="eng")
    await tg.send(USER, "/start")
    data = tg.callback_data(USER)
    assert "menu_join_room" in data and "menu_user_profile" in data


async def test_first_start_by_invitation_link_offers_language_then_invitation(tg, session):
    await make_user(session, 2002, language="eng")
    await make_room(session, owner_id=2002, number=654321, name="Family")

    await tg.send(USER, "/start room_654321")
    assert f"slct_lang_eng_f_inv_wlc_msg_654321" in tg.callback_data(USER)

    await tg.click(USER, "slct_lang_eng_f_inv_wlc_msg_654321")
    await tg.click(USER, tg.callback_data(USER)[0])
    assert "room_invite_654321" in tg.callback_data(USER)


async def test_start_reenables_disabled_user(tg, session):
    await make_user(session, USER, is_active=False)
    await tg.send(USER, "/start")
    assert (await get_user(session, USER)).is_active


async def test_start_clears_any_pending_state(tg):
    await tg.send(USER, "/start")
    await tg.click(USER, "menu_create_new_room")
    assert await tg.state(USER) is not None
    await tg.send(USER, "/start")
    assert await tg.state(USER) is None


async def test_main_menu_reminds_to_fill_profile_when_it_is_empty(tg, session):
    await tg.send(USER, "/start")
    await tg.click(USER, "root_menu")
    lang = await _lang(tg)
    assert tg.last_text(USER).startswith(lang.messages.main_menu.menu_reminder)


async def test_main_menu_has_no_reminder_when_profile_is_filled(tg, session):
    from app.core.config.app_config import load_config
    from app.core.encryption import CryptData
    crypt = CryptData(load_config().encryption.key)
    await make_user(session, USER, encrypted_address=crypt.encrypt("Street 1"),
                    encrypted_number=crypt.encrypt("+77001234567"))
    await tg.click(USER, "root_menu")
    lang = await _lang(tg)
    assert not tg.last_text(USER).startswith(lang.messages.main_menu.menu_reminder)


async def test_main_menu_lists_rooms_user_owns_and_joined(tg, session):
    await make_user(session, USER)
    await make_user(session, 2002)
    await make_room(session, owner_id=USER, number=111111, name="Mine")
    await make_room(session, owner_id=2002, number=222222, name="Friends", members=(USER,))

    await tg.click(USER, "root_menu")

    data = tg.callback_data(USER)
    assert "room_menu_111111" in data
    assert "room_menu_222222" in data


async def test_main_menu_works_when_room_owner_deleted_account(tg, session):
    """rooms.owner_id is ON DELETE SET NULL, so a room may have no owner."""
    await make_user(session, USER)
    await make_room(session, owner_id=USER, number=111111)
    await make_room(session, owner_id=None, number=222222, members=(USER,))
    await tg.click(USER, "root_menu")
    assert "room_menu_222222" in tg.callback_data(USER)


async def test_create_room_button_hidden_when_limit_reached(tg, session):
    await make_user(session, USER)
    for n in range(3):
        await make_room(session, owner_id=USER, number=100000 + n)
    await tg.click(USER, "root_menu")
    assert "menu_create_new_room" not in tg.callback_data(USER)


async def test_finished_games_do_not_count_toward_the_limit(tg, session):
    await make_user(session, USER)
    for n in range(3):
        await make_room(session, owner_id=USER, number=100000 + n, is_closed=True)
    await make_room(session, owner_id=USER, number=100003)
    await tg.click(USER, "root_menu")
    assert "menu_create_new_room" in tg.callback_data(USER)


async def test_start_with_room_deep_link_shows_invitation(tg, session):
    await make_user(session, 2002)
    await make_room(session, owner_id=2002, number=654321, name="Family")
    await make_user(session, USER, language="eng")

    await tg.send(USER, "/start room_654321")

    assert "Family" in tg.last_text(USER)
    assert "room_invite_654321" in tg.callback_data(USER)


async def test_start_with_deep_link_to_missing_room_does_not_crash(tg, session):
    await make_user(session, USER, language="eng")
    await tg.send(USER, "/start room_999999")
    assert tg.messages(USER), "user must get some answer"


async def test_start_with_malformed_deep_link_does_not_crash(tg, session):
    await make_user(session, USER, language="eng")
    await tg.send(USER, "/start room_abc")
    assert tg.messages(USER)


async def test_about_command(tg, session):
    await make_user(session, USER, language="eng")
    await tg.send(USER, "/about")
    assert "support_account" in tg.last_text(USER)


async def test_about_ends_with_the_version(tg, session):
    await make_user(session, USER, language="ru")
    await tg.send(USER, "/about")
    assert tg.last_text(USER).endswith(f"🏷 Версия {__version__}")


def test_readme_shows_the_same_version():
    root = Path(__file__).resolve().parents[2]
    assert f"**Current version: {__version__}**" in (root / "README.md").read_text(encoding="utf-8")
    assert f"**Текущая версия: {__version__}**" in (root / "README.ru.md").read_text(encoding="utf-8")


async def test_about_button(tg, session):
    await make_user(session, USER, language="eng")
    await tg.click(USER, "menu_about_game")
    assert "support_account" in tg.last_text(USER)
    assert tg.callback_data(USER) == ["menu_donate", "root_menu"]


async def test_menu_button_from_results_message_opens_menu(tg, session):
    """Result/notification messages carry a 'Menu' button with callback 'start_menu'."""
    await make_user(session, USER, language="eng")
    await tg.click(USER, "start_menu")
    assert "menu_user_profile" in tg.callback_data(USER)


async def test_cancel_returns_to_main_menu_and_clears_state(tg, session):
    await make_user(session, USER, language="eng")
    await tg.click(USER, "menu_join_room")
    assert await tg.state(USER) is not None
    await tg.click(USER, "cancel")
    assert await tg.state(USER) is None
    assert "menu_user_profile" in tg.callback_data(USER)


async def _lang(tg, code="ru"):
    from app.bot.languages.loader import language_return_dataclass
    from app.core.redis import get_redis_client
    return await language_return_dataclass(get_redis_client(), code)
