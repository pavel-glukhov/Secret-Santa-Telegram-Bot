"""
Translations. The JSON files are validated and loaded at startup: into
Redis (shared by all processes) and into the memory of this process, from
which every update reads them without a Redis round trip and without
parsing the dictionary again. Redis is read only when the memory copy is
empty (a process that did not load the files).
"""
import json
import logging
import os

from pydantic import ValidationError
from redis import Redis

from app.bot.languages.schemes import TranslationMainSchema

logger = logging.getLogger(__name__)

DEFAULT_LANGUAGE = 'eng'

# Telegram sends IETF language tags (e.g. "en", "en-US", "kk").
TELEGRAM_LANGUAGE_CODES = {
    'ru': 'ru',
    'uk': 'uk',
    'kk': 'kaz',
    'en': 'eng',
}

_translations: dict[str, TranslationMainSchema] = {}
_languages: list[str] = []
_selection_text: str | None = None


def resolve_language(telegram_language_code: str | None) -> str:
    """Map a Telegram language_code to one of the bot's dictionaries."""
    if not telegram_language_code:
        return DEFAULT_LANGUAGE
    base = telegram_language_code.split('-')[0].lower()
    return TELEGRAM_LANGUAGE_CODES.get(base, DEFAULT_LANGUAGE)


async def load_language_files_to_redis(directory: str, redis_client) -> None:
    """
    Validate the dictionaries of directory and load them into Redis and
    into memory. The bot does not start without one of its languages: a file
    that is not valid JSON raises ValueError, a dictionary that does not
    match TranslationMainSchema raises ValidationError.
    """
    global _selection_text
    dictionaries: dict[str, dict] = {}
    for filename in sorted(os.listdir(directory)):
        if not filename.endswith('.json'):
            continue
        try:
            with open(os.path.join(directory, filename), encoding='utf-8') as f:
                content: dict = json.load(f)
        except json.decoder.JSONDecodeError as ex:
            raise ValueError(f'{filename} is not valid JSON: {ex}') from ex
        name, dictionary = next(iter(content.items()))
        dictionaries[name] = dictionary

    translations = {name: TranslationMainSchema(**dictionary) for name, dictionary in dictionaries.items()}
    selection_text = ''.join(t.messages.main_menu.language_selection for t in translations.values())

    redis_client.delete('list_languages')
    for name, dictionary in dictionaries.items():
        redis_client.set(f'lang_{name}', json.dumps(dictionary, ensure_ascii=False))
        redis_client.rpush('list_languages', name)
    redis_client.set('language_selection_message', selection_text)

    _translations.clear()
    _translations.update(translations)
    _languages[:] = list(translations)
    _selection_text = selection_text


async def language_return_dataclass(
        redis_client: Redis, user_language: str | None) -> TranslationMainSchema:
    """
    Return the translation for user_language.
    Falls back to DEFAULT_LANGUAGE when the user has no language yet
    or the requested dictionary is not available.
    """
    if user_language and user_language in _translations:
        return _translations[user_language]
    if user_language and _translations:
        logger.warning(f'Language "{user_language}" is not available, falling back to "{DEFAULT_LANGUAGE}"')
    if DEFAULT_LANGUAGE in _translations:
        return _translations[DEFAULT_LANGUAGE]
    return _from_redis(redis_client, user_language)


def get_available_languages(redis_client: Redis) -> list[str]:
    return list(_languages) or redis_client.lrange('list_languages', 0, -1)


def get_language_selection_text(redis_client: Redis) -> str | None:
    """One text in all languages, built when the dictionaries are loaded."""
    return _selection_text if _selection_text is not None else redis_client.get('language_selection_message')


def _from_redis(redis_client: Redis, user_language: str | None) -> TranslationMainSchema:
    for language in dict.fromkeys(filter(None, (user_language, DEFAULT_LANGUAGE))):
        translation_str = redis_client.get(f'lang_{language}')
        if translation_str is None:
            continue
        if language != user_language and user_language:
            logger.warning(f'Language "{user_language}" is not available, falling back to "{DEFAULT_LANGUAGE}"')
        try:
            translation = TranslationMainSchema(**json.loads(translation_str))
        except ValidationError as e:
            logger.error(e)
            raise
        _translations[language] = translation
        return translation
    raise RuntimeError('Language dictionaries are not loaded into Redis')
