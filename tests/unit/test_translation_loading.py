"""Translations are loaded once, at startup; the bot does not start with a broken file."""
import json
import shutil

import pytest

from app.bot.languages import loader
from app.core.config.app_config import load_config

FOLDER = load_config().bot.language_folder


@pytest.fixture(autouse=True)
def the_real_ones_afterwards():
    yield
    loader.load_translations(FOLDER)


def test_a_language_is_loaded_once():
    assert loader.translation("eng") is loader.translation("eng")
    assert "Budget" in loader.translation("eng").messages.rooms_menu.main.text_control_room


@pytest.mark.parametrize("language", ["xx", None, ""])
def test_unknown_language_falls_back_to_english(language):
    assert loader.translation(language) is loader.translation("eng")


def test_languages_and_selection_text():
    assert set(loader.available_languages()) == {"eng", "ru", "uk", "kaz"}
    for language in loader.available_languages():
        assert loader.translation(language).messages.main_menu.language_selection in loader.language_selection_text()


@pytest.mark.parametrize("content", ['{"xx": {', json.dumps({"xx": {"messages": {}}})])
def test_a_broken_file_stops_the_start_and_names_itself(tmp_path, content):
    shutil.copy(f"{FOLDER}/eng.json", tmp_path)
    (tmp_path / "xx.json").write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match="xx.json"):
        loader.load_translations(str(tmp_path))
    assert set(loader.available_languages()) == {"eng", "ru", "uk", "kaz"}, "what was loaded stays"


def test_the_default_language_is_required(tmp_path):
    shutil.copy(f"{FOLDER}/ru.json", tmp_path)
    with pytest.raises(ValueError, match="eng"):
        loader.load_translations(str(tmp_path))
