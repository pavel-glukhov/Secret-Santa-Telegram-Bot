"""Profile flows: FSM data, phone validation, leaving a flow through menus."""
import json

import pytest

from app.bot.states.profiles_states import ChangeAddress
from tests.factories import get_user, make_user

USER = 1001


@pytest.fixture
async def user(session):
    return await make_user(session, USER, language="eng", first_name="Old", last_name="Name")


@pytest.mark.parametrize("button", ["profile_edit_name", "profile_edit_address",
                                    "profile_edit_number", "profile_edit_delete_all"])
async def test_flow_data_is_json_serializable(tg, user, button):
    await tg.click(USER, button)
    await tg.send(USER, "Ivan")
    json.dumps(await tg.data(USER))


@pytest.mark.parametrize("typed", ["+7 (701) 123-45-67", "87011234567", " +49 30 1234567 "])
async def test_phone_numbers_as_people_type_them(tg, session, user, typed):
    await tg.click(USER, "profile_edit_number")
    await tg.send(USER, typed)
    assert await tg.state(USER) is None
    assert (await get_user(session, USER)).get_number() == typed.strip()


@pytest.mark.parametrize("typed", ["my number is 87011234567, call after 6", "8701123456789012345",
                                   "123-45", "+7 701 123 45 67 or +7 702 000 00 00"])
async def test_text_that_is_not_one_phone_number_is_rejected(tg, session, user, typed):
    await tg.click(USER, "profile_edit_number")
    await tg.send(USER, typed)
    assert (await get_user(session, USER)).encrypted_number is None


async def test_name_of_spaces_only_is_not_stored(tg, session, user):
    await tg.click(USER, "profile_edit_name")
    await tg.send(USER, "   ")
    await tg.send(USER, "  Ivan  ")
    await tg.send(USER, "Petrov ")
    user = await get_user(session, USER)
    assert (user.first_name, user.last_name) == ("Ivan", "Petrov")


async def test_too_long_address_offers_cancel_not_back(tg, user):
    await tg.click(USER, "profile_edit_address")
    await tg.send(USER, "a" * 200)
    assert tg.callback_data(USER) == ["cancel"]


@pytest.mark.parametrize("menu", ["profile_edit", "menu_user_profile", "root_menu"])
async def test_menu_button_ends_unfinished_flow(tg, session, user, menu):
    await tg.click(USER, "profile_edit_address")
    assert await tg.state(USER) == ChangeAddress.waiting_for_address_information.state
    await tg.click(USER, menu)
    assert await tg.state(USER) is None

    await tg.send(USER, "just chatting")
    assert (await get_user(session, USER)).encrypted_address is None


async def test_cancelled_deletion_says_so(tg, user):
    await tg.click(USER, "profile_edit_delete_all")
    await tg.click(USER, "cancel_deletion")
    assert "wrong command" not in tg.last_text(USER)
