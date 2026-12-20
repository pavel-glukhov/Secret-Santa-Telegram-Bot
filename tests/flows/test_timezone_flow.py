"""Timezone selection: reachability of every country, Back on every step."""
import json

from tests.factories import get_user, make_user

USER = 1001


async def _start(tg, session):
    await make_user(session, USER, language="eng")
    await tg.click(USER, "change_time_zone")


async def _countries_of(tg, letter):
    await tg.click(USER, f"selected_letter:{letter}")
    seen, page = set(), 1
    while True:
        seen |= {d for d in tg.callback_data(USER) if d.startswith("selected_country:")}
        if f"next_country:{letter}:{page}" not in tg.callback_data(USER):
            return seen
        await tg.click(USER, f"next_country:{letter}:{page}")
        page += 1


async def test_flow_data_is_json_serializable(tg, session):
    await _start(tg, session)
    json.dumps(await tg.data(USER))


async def test_only_letters_with_countries_are_offered(tg, session):
    await _start(tg, session)
    assert "selected_letter:X" not in tg.callback_data(USER)


async def test_country_with_diacritic_is_listed_under_its_letter(tg, session):
    await _start(tg, session)
    assert "selected_country:AX" in await _countries_of(tg, "A")  # Åland Islands


async def test_every_screen_has_back(tg, session):
    await _start(tg, session)
    assert "profile_edit" in tg.callback_data(USER)

    await tg.click(USER, "selected_letter:K")
    assert "change_time_zone" in tg.callback_data(USER)

    await tg.click(USER, "selected_country:KZ")
    assert "selected_letter:K" in tg.callback_data(USER)

    await tg.click(USER, "selected_letter:K")  # Back from the timezones
    assert "selected_country:KZ" in tg.callback_data(USER)
    await tg.click(USER, "selected_country:KZ")
    await tg.click(USER, "selected_timezone:Asia/Almaty")
    assert (await get_user(session, USER)).timezone == "Asia/Almaty"


async def test_next_page_keeps_the_question(tg, session):
    await _start(tg, session)
    await tg.click(USER, "selected_letter:S")
    question = tg.last_text(USER)
    await tg.click(USER, "next_country:S:1")
    assert tg.last_text(USER) == question


async def test_page_beyond_the_last_shows_the_last(tg, session):
    await _start(tg, session)
    await tg.click(USER, "selected_letter:S")
    await tg.click(USER, "next_country:S:99")
    assert any(d.startswith("selected_country:") for d in tg.callback_data(USER))
