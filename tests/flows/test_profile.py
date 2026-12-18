"""Profile FSMs: name, address, phone, delete data; language; timezone; wishes."""
from app.bot.states.profiles_states import (ChangeAddress, ChangePhoneNuber,
                                            ChangeUserName,
                                            DeleteUserInformation)
from app.bot.states.time_zones_states import TimeZoneStates
from app.bot.states.wishes_states import ChangeWish
from tests.factories import get_user, make_room, make_user, wish_of

USER = 1001
ROOM = 678901


async def _user(session, **fields):
    fields.setdefault("language", "eng")
    return await make_user(session, USER, **fields)


async def test_profile_view(tg, session):
    await _user(session, first_name="Ann", last_name="Lee", timezone="Europe/Berlin")
    await tg.click(USER, "menu_user_profile")
    text = tg.last_text(USER)
    assert "Ann Lee" in text and "Europe/Berlin" in text
    assert set(tg.callback_data(USER)) == {"profile_edit", "root_menu"}


async def test_profile_edit_menu(tg, session):
    await _user(session)
    await tg.click(USER, "profile_edit")
    assert set(tg.callback_data(USER)) == {
        "profile_edit_name", "profile_edit_address", "profile_edit_number", "change_time_zone",
        "profile_language", "profile_edit_delete_all", "menu_user_profile"}


# --- name -------------------------------------------------------------------

async def test_change_name_two_steps(tg, session):
    await _user(session)
    await tg.click(USER, "profile_edit_name")
    assert await tg.state(USER) == ChangeUserName.waiting_for_first_name.state
    await tg.send(USER, "Ivan")
    assert await tg.state(USER) == ChangeUserName.waiting_for_last_name.state
    await tg.send(USER, "Petrov")
    assert await tg.state(USER) is None
    user = await get_user(session, USER)
    assert (user.first_name, user.last_name) == ("Ivan", "Petrov")


async def test_too_long_first_name_is_rejected(tg, session):
    """users.first_name is VARCHAR(128)."""
    await _user(session, first_name="Old")
    await tg.click(USER, "profile_edit_name")
    await tg.send(USER, "N" * 200)
    await tg.send(USER, "Petrov")
    assert (await get_user(session, USER)).first_name == "Old"


# --- address ----------------------------------------------------------------

async def test_change_address_is_stored_encrypted(tg, session):
    await _user(session)
    await tg.click(USER, "profile_edit_address")
    assert await tg.state(USER) == ChangeAddress.waiting_for_address_information.state
    await tg.send(USER, "Almaty, Abay 1, apt 5")
    assert await tg.state(USER) is None
    user = await get_user(session, USER)
    assert user.encrypted_address and b"Abay" not in user.encrypted_address
    assert user.get_address() == "Almaty, Abay 1, apt 5"


async def test_too_long_address_keeps_state(tg, session):
    await _user(session)
    await tg.click(USER, "profile_edit_address")
    await tg.send(USER, "a" * 200)
    assert await tg.state(USER) == ChangeAddress.waiting_for_address_information.state
    assert (await get_user(session, USER)).encrypted_address is None


# --- phone ------------------------------------------------------------------

async def test_change_phone(tg, session):
    await _user(session)
    await tg.click(USER, "profile_edit_number")
    assert await tg.state(USER) == ChangePhoneNuber.waiting_for_phone_number.state
    await tg.send(USER, "+7 701 123 45 67")
    assert await tg.state(USER) is None
    assert (await get_user(session, USER)).get_number() == "+7 701 123 45 67"


async def test_invalid_phone_keeps_state(tg, session):
    await _user(session)
    await tg.click(USER, "profile_edit_number")
    await tg.send(USER, "call me")
    assert await tg.state(USER) == ChangePhoneNuber.waiting_for_phone_number.state
    assert (await get_user(session, USER)).encrypted_number is None


async def test_invalid_phone_with_html_is_echoed_safely(tg, session):
    await _user(session)
    await tg.click(USER, "profile_edit_number")
    await tg.send(USER, "<script>")
    assert tg.api.errors == []


# --- delete personal data ---------------------------------------------------

async def test_delete_personal_data_confirm(tg, session):
    from app.core.config.app_config import load_config
    from app.core.encryption import CryptData
    crypt = CryptData(load_config().encryption.key)
    await _user(session, first_name="Ann", last_name="Lee",
                encrypted_address=crypt.encrypt("x"), encrypted_number=crypt.encrypt("1"))
    await tg.click(USER, "profile_edit_delete_all")
    assert await tg.state(USER) == DeleteUserInformation.waiting_for_conformation.state
    await tg.click(USER, "confirm_deletion")
    assert await tg.state(USER) is None
    user = await get_user(session, USER)
    assert (user.first_name, user.last_name, user.encrypted_address, user.encrypted_number) == \
        (None, None, None, None)


async def test_delete_personal_data_cancel(tg, session):
    await _user(session, first_name="Ann")
    await tg.click(USER, "profile_edit_delete_all")
    await tg.click(USER, "cancel_deletion")
    assert await tg.state(USER) is None
    assert (await get_user(session, USER)).first_name == "Ann"


async def test_profile_view_after_data_deleted(tg, session):
    await _user(session, first_name=None, last_name=None, username=None)
    await tg.click(USER, "menu_user_profile")
    assert "None" not in tg.last_text(USER)


# --- language ---------------------------------------------------------------

async def test_change_language_from_profile(tg, session):
    await _user(session, language="ru")
    await tg.click(USER, "profile_language")
    data = tg.callback_data(USER)
    assert {f"slct_lang_{c}_f_profile_edit" for c in ("eng", "ru", "kaz", "uk")} <= set(data)
    await tg.click(USER, "slct_lang_kaz_f_profile_edit")
    assert (await get_user(session, USER)).language == "kaz"
    assert tg.callback_data(USER) == ["profile_edit"]


async def test_language_change_is_applied_to_next_update(tg, session):
    await _user(session, language="ru")
    await tg.click(USER, "slct_lang_eng")
    await tg.click(USER, "menu_about_game")
    assert "Secret Santa" in tg.last_text(USER) or "secret santa" in tg.last_text(USER).lower()


# --- timezone ---------------------------------------------------------------

async def test_timezone_selection_flow(tg, session):
    await _user(session)
    await tg.click(USER, "change_time_zone")
    assert await tg.state(USER) == TimeZoneStates.selecting_country.state
    assert "selected_letter:K" in tg.callback_data(USER)

    await tg.click(USER, "selected_letter:K")
    assert await tg.state(USER) == TimeZoneStates.selecting_timezone.state
    assert "selected_country:KZ" in tg.callback_data(USER)

    await tg.click(USER, "selected_country:KZ")
    assert await tg.state(USER) == TimeZoneStates.confirmation.state
    assert "selected_timezone:Asia/Almaty" in tg.callback_data(USER)

    await tg.click(USER, "selected_timezone:Asia/Almaty")
    assert await tg.state(USER) is None
    assert (await get_user(session, USER)).timezone == "Asia/Almaty"
    assert tg.callback_data(USER) == ["profile_edit"]


async def test_timezone_country_pagination(tg, session):
    await _user(session)
    await tg.click(USER, "change_time_zone")
    await tg.click(USER, "selected_letter:S")
    first_page = set(tg.callback_data(USER))
    assert "next_country:S:1" in first_page
    await tg.click(USER, "next_country:S:1")
    second_page = set(tg.callback_data(USER))
    assert "prev_country:S:2" in second_page
    assert first_page != second_page
    await tg.click(USER, "prev_country:S:2")
    assert set(tg.callback_data(USER)) == first_page


async def test_timezone_pagination_for_country_with_many_zones(tg, session):
    await _user(session)
    await tg.click(USER, "change_time_zone")
    await tg.click(USER, "selected_letter:U")
    await tg.click(USER, "selected_country:US")
    assert "next_timezone:US:1" in tg.callback_data(USER)
    await tg.click(USER, "next_timezone:US:1")
    assert "prev_timezone:US:2" in tg.callback_data(USER)


async def test_timezone_from_game_menu_returns_to_game_menu(tg, session):
    await _user(session)
    await make_room(session, owner_id=USER, number=ROOM)
    await tg.click(USER, f"change_time_zone_{ROOM}")
    await tg.click(USER, "selected_letter:K")
    await tg.click(USER, "selected_country:KZ")
    await tg.click(USER, "selected_timezone:Asia/Almaty")
    assert tg.callback_data(USER) == [f"room_start-game_{ROOM}"]


# --- wishes -----------------------------------------------------------------

async def test_show_and_change_wish(tg, session):
    await _user(session)
    await make_room(session, owner_id=USER, number=ROOM, name="Family", wishes={USER: "Socks"})
    await tg.click(USER, f"room_show-wish_{ROOM}")
    assert "Socks" in tg.last_text(USER)

    await tg.click(USER, f"room_change-wish_{ROOM}")
    assert await tg.state(USER) == ChangeWish.waiting_for_wishes.state
    await tg.send(USER, "Gloves")
    assert await tg.state(USER) is None
    assert await wish_of(session, USER, ROOM) == "Gloves"


async def test_too_long_wish_change_is_rejected(tg, session):
    await _user(session)
    await make_room(session, owner_id=USER, number=ROOM, wishes={USER: "Socks"})
    await tg.click(USER, f"room_change-wish_{ROOM}")
    await tg.send(USER, "w" * 300)
    assert await wish_of(session, USER, ROOM) == "Socks"


async def test_show_wish_when_user_has_none(tg, session):
    await _user(session)
    await make_room(session, owner_id=USER, number=ROOM)
    await tg.click(USER, f"room_show-wish_{ROOM}")
    assert "None" not in tg.last_text(USER)
