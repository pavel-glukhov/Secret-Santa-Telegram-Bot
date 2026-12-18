"""Pure helpers: pagination, callback parsing, formatters, config, crypto, random time."""
import random
from types import SimpleNamespace

import pytest

from app.bot.handlers.game.startgame_main import _get_random_time
from app.bot.handlers.pagination import Pagination
from app.bot.handlers.rooms.members import _generate_user_name_list
from app.bot.handlers.start.language import (build_language_dict,
                                             get_source_to_next_callback)
from app.bot.handlers.formatters import get_full_name
from app.core.config.app_config import load_config, webhook_settings
from app.core.encryption import CryptData


# --- pagination -------------------------------------------------------------

def _page(items, page, size=5):
    markup = Pagination(items, size, "next", "prev", callback_prefix="sel").inline_pagination(page)
    rows = markup.inline_keyboard
    items_on_page = [b.callback_data for row in rows for b in row if b.callback_data.startswith("sel:")]
    nav = [b.callback_data for row in rows for b in row if not b.callback_data.startswith("sel:")]
    return items_on_page, nav


def test_pagination_single_page_has_no_navigation():
    items, nav = _page(list("abc"), 1)
    assert items == ["sel:a", "sel:b", "sel:c"] and nav == []


@pytest.mark.parametrize("count", [6, 10, 11, 23, 25])
def test_pagination_every_page_reachable(count):
    data = [str(i) for i in range(count)]
    total = -(-count // 5)
    seen = []
    for page in range(1, total + 1):
        items, nav = _page(data, page)
        seen += items
        assert ("next:%d" % page in nav) == (page < total), (page, nav)
        assert ("prev:%d" % page in nav) == (page > 1), (page, nav)
    assert seen == ["sel:" + d for d in data]


# --- language callback parsing ----------------------------------------------

@pytest.mark.parametrize("data, expected", [
    ("slct_lang_eng", {"language": "eng", "source": "root_menu"}),
    ("slct_lang_ru_f_profile_edit", {"language": "ru", "source": "profile_edit"}),
    ("slct_lang_kaz_f_inv_wlc_msg_123456", {"language": "kaz", "source": "inv_wlc_msg_123456"}),
    ("slct_lang_uk_f_room_invite_123456", {"language": "uk", "source": "room_invite_123456"}),
])
def test_get_source_to_next_callback(data, expected):
    assert get_source_to_next_callback(data) == expected


def test_language_buttons_fit_callback_limit():
    langs = ["eng", "ru", "kaz", "uk"]
    for source in (None, "profile_edit", "inv_wlc_msg_99999999"):
        for data in build_language_dict(langs, source).values():
            assert len(data.encode()) <= 64
            assert get_source_to_next_callback(data)["language"] in langs


# --- formatters ---------------------------------------------------------------

@pytest.mark.parametrize("first, last, username, expected", [
    ("Ann", "Lee", "ann", "Ann Lee"),
    ("Ann", None, "ann", "Ann"),
    (None, None, "ann", "ann"),
])
def test_get_full_name(first, last, username, expected):
    assert get_full_name(SimpleNamespace(first_name=first, last_name=last, username=username)) == expected


def test_member_list_formatting():
    members = [
        SimpleNamespace(first_name="Ann", last_name="Lee", username="ann"),
        SimpleNamespace(first_name="Bob", last_name=None, username="bob"),
        SimpleNamespace(first_name="Cid", last_name="Ray", username=None),
        SimpleNamespace(first_name="Dan", last_name=None, username=None),
    ]
    assert _generate_user_name_list(members) == (
        "1) @ann - Ann Lee\n2) @bob - Bob\n3) Cid Ray\n4) Dan\n")


# --- random time in range (used for draw time ranges) ------------------------

@pytest.mark.parametrize("start, end", [("00:00", "06:00"), ("21:00", "00:00"), ("09:00", "12:00")])
def test_random_time_within_range(start, end):
    random.seed(1)
    to_min = lambda s: int(s[:2]) * 60 + int(s[3:])  # noqa: E731
    lo, hi = to_min(start), to_min(end) or 24 * 60
    for _ in range(200):
        assert lo <= to_min(_get_random_time(start, end)) < hi


# --- crypto -------------------------------------------------------------------

def test_crypt_roundtrip():
    crypt = CryptData(load_config().encryption.key)
    token = crypt.encrypt("Almaty")
    assert token != b"Almaty"
    assert crypt.decrypt(token) == b"Almaty"


# --- config -------------------------------------------------------------------

def test_postgres_url_uses_configured_port():
    db = load_config().db
    assert f"@{db.host}:{db.port}/" in db.postgres_url


def test_webhook_settings():
    cfg = load_config()
    settings = webhook_settings(cfg)
    assert settings["webhook_path"] == f"/bot/{cfg.bot.token}"
    assert settings["webhook_url"] == f"https://santa.example.com/bot/{cfg.bot.token}"


@pytest.mark.parametrize("length, ok", [(4, False), (5, True), (8, True), (9, False)])
def test_room_number_length_validation(length, ok):
    from app.core.config.app_config_validation import validate_room_length_value
    cfg = SimpleNamespace(room=SimpleNamespace(room_number_length=length))
    if ok:
        validate_room_length_value(cfg)
    else:
        with pytest.raises(SystemExit):
            validate_room_length_value(cfg)


# --- middleware: room number from callback data ------------------------------

@pytest.mark.parametrize("data, expected", [
    ("room_menu_123456", 123456),
    ("room_change-game-dt_123456", 123456),
    ("root_menu", None),
    ("change_time_zone", None),
    ("selected_letter:K", None),
])
async def test_room_number_middleware(data, expected):
    from app.bot.middlewares.room_number_middleware import RoomNumberMiddleware
    captured = {}

    async def handler(event, payload):
        captured.update(payload)

    await RoomNumberMiddleware()(handler, SimpleNamespace(data=data), {})
    assert captured["room_number"] == expected
