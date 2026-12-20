import json
import logging
import os

from pydantic import ValidationError
from redis import Redis

from app.bot.languages.schemes import TranslationMainSchema

logger = logging.getLogger(__name__)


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


DEFAULT_LANGUAGE = 'ru'


async def language_return_dataclass(
        redis_client: Redis, user_language: str | None) -> TranslationMainSchema:
    """Return a user's translations, falling back to Russian if unavailable.

    Older user records may have a NULL language, and Redis may not contain a
    key for a stale/unsupported language code. Neither case should abort the
    scheduled result mailing job.
    """
    requested_language = user_language or DEFAULT_LANGUAGE
    translation_str = redis_client.get(f'lang_{requested_language}')

    if translation_str is None and requested_language != DEFAULT_LANGUAGE:
        logger.warning(
            "Translation 'lang_%s' is missing in Redis; falling back to '%s'.",
            requested_language,
            DEFAULT_LANGUAGE,
        )
        translation_str = redis_client.get(f'lang_{DEFAULT_LANGUAGE}')

    if translation_str is None:
        raise RuntimeError(
            f"Translation 'lang_{DEFAULT_LANGUAGE}' is missing in Redis. "
            "Check that language files were loaded during application startup."
        )

    try:
        # json.loads accepts both Redis bytes responses and decoded strings.
        translation: dict = json.loads(translation_str)
        return TranslationMainSchema(**translation)
    except (json.decoder.JSONDecodeError, UnicodeDecodeError, ValidationError) as exc:
        logger.error(
            "Could not load translation for language '%s': %s",
            requested_language,
            exc,
        )
        if requested_language != DEFAULT_LANGUAGE:
            fallback_str = redis_client.get(f'lang_{DEFAULT_LANGUAGE}')
            if fallback_str is not None:
                try:
                    return TranslationMainSchema(**json.loads(fallback_str))
                except (json.decoder.JSONDecodeError, UnicodeDecodeError, ValidationError) as fallback_exc:
                    raise RuntimeError(
                        f"Fallback translation '{DEFAULT_LANGUAGE}' is invalid."
                    ) from fallback_exc
        raise RuntimeError(
            f"Translation for language '{requested_language}' is invalid, "
            f"and no valid '{DEFAULT_LANGUAGE}' fallback is available."
        ) from exc
