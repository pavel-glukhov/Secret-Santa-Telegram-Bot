import json
import logging
import os

from pydantic import ValidationError
from redis import Redis

from app.bot.languages.schemes import TranslationMainSchema

logger = logging.getLogger(__name__)

DEFAULT_LANGUAGE = 'ru'

# Telegram sends IETF language tags (e.g. "en", "en-US", "kk").
TELEGRAM_LANGUAGE_CODES = {
    'ru': 'ru',
    'uk': 'uk',
    'kk': 'kaz',
    'en': 'eng',
}


def resolve_language(telegram_language_code: str | None) -> str:
    """Map a Telegram language_code to one of the bot's dictionaries."""
    if not telegram_language_code:
        return DEFAULT_LANGUAGE
    base = telegram_language_code.split('-')[0].lower()
    return TELEGRAM_LANGUAGE_CODES.get(base, DEFAULT_LANGUAGE)


async def load_language_files_to_redis(directory: str, redis_client) -> None:
    redis_client.delete('list_languages')
    language_selection_message = ''

    for filename in os.listdir(directory):
        if filename.endswith('.json'):
            file_path = os.path.join(directory, filename)
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    lang: dict = json.load(f)
                    lang_name = list(lang.keys())[0]
                    language_selection_message = language_selection_message + lang.get(
                        lang_name).get('messages').get('main_menu').get('language_selection')

                    redis_client.set(
                        'language_selection_message',
                        language_selection_message)
                    redis_client.set(
                        f'lang_{lang_name}', json.dumps(
                            lang.get(lang_name), ensure_ascii=False))
                    redis_client.rpush('list_languages', list(lang.keys())[0])
            except json.decoder.JSONDecodeError as ex:
                logger.error(f'{filename}: {ex.msg}')
                continue
    return None


async def language_return_dataclass(
        redis_client: Redis, user_language: str | None) -> TranslationMainSchema:
    """
    Return the translation for user_language.
    Falls back to DEFAULT_LANGUAGE when the user has no language yet
    or the requested dictionary is not available.
    """
    translation_str = redis_client.get(f'lang_{user_language}') if user_language else None

    if translation_str is None:
        if user_language:
            logger.warning(
                f'Language "{user_language}" is not available, '
                f'falling back to "{DEFAULT_LANGUAGE}"'
            )
        translation_str = redis_client.get(f'lang_{DEFAULT_LANGUAGE}')

    if translation_str is None:
        raise RuntimeError('Language dictionaries are not loaded into Redis')

    try:
        return TranslationMainSchema(**json.loads(translation_str))
    except ValidationError as e:
        logger.error(e)
        raise
