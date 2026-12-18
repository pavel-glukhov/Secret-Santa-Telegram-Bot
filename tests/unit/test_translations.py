"""Language dictionaries: schema validity and placeholder consistency across languages."""
import json
import re
import string
from pathlib import Path

import pytest

from app.bot.languages.schemes import TranslationMainSchema
from app.core.config.app_config import load_config
from tests.fake_telegram import validate_html

FOLDER = Path(load_config().bot.language_folder)
FILES = sorted(FOLDER.glob("*.json"))
REFERENCE = "eng"


def _load(path: Path) -> tuple[str, dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    (code, body), = data.items()
    return code, body


def _flatten(node, prefix=""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _flatten(v, f"{prefix}.{k}" if prefix else k)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _flatten(v, f"{prefix}[{i}]")
    else:
        yield prefix, node


def _placeholders(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


LANGS = dict(_load(p) for p in FILES)


def test_all_four_languages_present():
    assert set(LANGS) == {"eng", "ru", "kaz", "uk"}


@pytest.mark.parametrize("code", sorted(LANGS))
def test_language_matches_schema(code):
    TranslationMainSchema(**LANGS[code])


@pytest.mark.parametrize("code", sorted(set(LANGS) - {REFERENCE}))
def test_same_keys_as_reference(code):
    ref = dict(_flatten(LANGS[REFERENCE]))
    other = dict(_flatten(LANGS[code]))
    assert set(other) == set(ref)


@pytest.mark.parametrize("code", sorted(set(LANGS) - {REFERENCE}))
def test_same_placeholders_as_reference(code):
    ref = dict(_flatten(LANGS[REFERENCE]))
    mismatches = {
        key: (sorted(_placeholders(ref[key])), sorted(_placeholders(value)))
        for key, value in _flatten(LANGS[code])
        if isinstance(value, str) and key in ref and _placeholders(ref[key]) != _placeholders(value)
    }
    assert mismatches == {}


@pytest.mark.parametrize("code", sorted(LANGS))
def test_texts_are_valid_telegram_html(code):
    broken = {}
    for key, value in _flatten(LANGS[code]):
        if isinstance(value, str):
            try:
                validate_html(re.sub(r"\{[^{}]*\}", "x", value))
            except Exception as err:  # noqa: BLE001
                broken[key] = getattr(err, "description", str(err))
    assert broken == {}


@pytest.mark.parametrize("code", sorted(LANGS))
def test_button_texts_are_unique_within_a_keyboard(code):
    """Keyboards are built from dicts keyed by button text: equal texts collapse into one button."""
    buttons = LANGS[code]["buttons"]
    room_buttons = buttons["room_menu"]["user_room_buttons"]
    owner_keyboard = [room_buttons[k] for k in (
        "start_game", "room_member_list", "invite_friend", "configuration", "room_show_wish")]
    owner_keyboard.append(buttons["return_back_button"])
    assert len(owner_keyboard) == len(set(owner_keyboard))
