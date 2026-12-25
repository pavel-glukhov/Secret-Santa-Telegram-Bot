"""
Translations. The JSON files are validated and loaded into memory once, at
startup; every text is read from there.
"""
import json
import logging
from pathlib import Path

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


def resolve_language(telegram_language_code: str | None) -> str:
    """Map a Telegram language_code to one of the bot's dictionaries."""
    if not telegram_language_code:
        return DEFAULT_LANGUAGE
    base = telegram_language_code.split('-')[0].lower()
    return TELEGRAM_LANGUAGE_CODES.get(base, DEFAULT_LANGUAGE)


def load_translations(directory: str) -> None:
    """
    Load the dictionaries of directory. The bot does not start without one of
    its languages: ValueError for a file that is not valid JSON or does not
    match TranslationMainSchema, and when the default language is missing.
    """
    translations = {}
    for file in sorted(Path(directory).glob('*.json')):
        try:
            name, dictionary = next(iter(json.loads(file.read_text(encoding='utf-8')).items()))
            translations[name] = TranslationMainSchema(**dictionary)
        except ValueError as e:  # JSONDecodeError and ValidationError are ValueErrors
            raise ValueError(f'{file.name}: {e}') from e
    if DEFAULT_LANGUAGE not in translations:
        raise ValueError(f'the default language "{DEFAULT_LANGUAGE}" is missing in {directory}')
    _translations.clear()
    _translations.update(translations)


def translation(language: str | None) -> TranslationMainSchema:
    """The texts in this language; in DEFAULT_LANGUAGE for a user without a language or with an unknown one."""
    if language and language not in _translations:
        logger.warning(f'Language "{language}" is not available, falling back to "{DEFAULT_LANGUAGE}"')
    return _translations.get(language) or _translations[DEFAULT_LANGUAGE]


def available_languages() -> list[str]:
    return list(_translations)


def language_selection_text() -> str:
    """One text in all languages."""
    return ''.join(lang.messages.main_menu.language_selection for lang in _translations.values())
