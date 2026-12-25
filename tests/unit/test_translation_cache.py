"""Translations are read from memory after loading, not from Redis on every update."""
import json
from unittest.mock import Mock

import fakeredis
import pytest
from pydantic import ValidationError

from app.bot.languages import loader
from app.core.config.app_config import load_config

FOLDER = load_config().bot.language_folder


def _redis_that_fails():
    return Mock(get=Mock(side_effect=AssertionError("Redis read")),
                lrange=Mock(side_effect=AssertionError("Redis read")))


@pytest.fixture
async def loaded():
    await loader.load_language_files_to_redis(FOLDER, fakeredis.FakeRedis(decode_responses=True))


async def test_translation_comes_from_memory(loaded):
    lang = await loader.language_return_dataclass(_redis_that_fails(), "eng")
    assert lang is await loader.language_return_dataclass(_redis_that_fails(), "eng")
    assert "Budget" in lang.messages.rooms_menu.main.text_control_room


async def test_unknown_language_falls_back_to_default_from_memory(loaded):
    lang = await loader.language_return_dataclass(_redis_that_fails(), "xx")
    assert lang is await loader.language_return_dataclass(_redis_that_fails(), loader.DEFAULT_LANGUAGE)


async def test_languages_and_selection_text_from_memory(loaded):
    assert set(loader.get_available_languages(_redis_that_fails())) == {"eng", "ru", "uk", "kaz"}
    assert loader.get_language_selection_text(_redis_that_fails())


async def test_invalid_dictionary_is_refused_at_loading(tmp_path):
    (tmp_path / "xx.json").write_text(json.dumps({"xx": {"messages": {}}}), encoding="utf-8")
    with pytest.raises(ValidationError):
        await loader.load_language_files_to_redis(str(tmp_path), fakeredis.FakeRedis(decode_responses=True))


async def test_a_broken_file_stops_the_start_and_names_itself(tmp_path):
    (tmp_path / "xx.json").write_text('{"xx": {', encoding="utf-8")
    with pytest.raises(ValueError, match="xx.json"):
        await loader.load_language_files_to_redis(str(tmp_path), fakeredis.FakeRedis(decode_responses=True))
