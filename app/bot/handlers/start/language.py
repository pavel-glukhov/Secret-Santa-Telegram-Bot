"""Choosing the bot language: on the first /start and from the profile."""
import logging
import re

from aiogram import F, Router, types
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.formatting import format_html
from app.bot.keyborads.common import generate_inline_keyboard
from app.bot.languages.loader import language_return_dataclass
from app.core.database.repo.users import UserRepo
from app.core.redis import get_redis_client

logger = logging.getLogger(__name__)
router = Router()

LANGUAGE_CALLBACK_RE = re.compile(
    r"slct_lang_([a-z]{2,3})(?:_f_(profile_edit|room_invite_\d+|inv_wlc_msg_\d+))?"
)


@router.callback_query(F.data == "profile_language")
async def choose_language_from_profile(callback: types.CallbackQuery,
                                       available_languages: list[str]):
    await send_language_selection(callback, available_languages)


@router.callback_query(F.data.startswith('slct_lang_'))
async def update_language(callback: types.CallbackQuery,
                          session: AsyncSession,
                          available_languages: list[str],
                          event_from_user: types.User):
    parsed = get_source_to_next_callback(callback.data)
    language = parsed['language']
    if language not in available_languages:
        # callback data comes from the client: never store an unknown language
        logger.warning(f'Unknown language [{callback.data}] from [{event_from_user.id}]')
        return

    await UserRepo(session).update_user(user_id=event_from_user.id, language=language)

    lang = await language_return_dataclass(get_redis_client(), language)
    await callback.message.edit_text(
        text=format_html(lang.messages.main_menu.select_language_answer, language=language.upper()),
        reply_markup=generate_inline_keyboard({lang.buttons.continue_button: parsed['source']})
    )


async def send_language_selection(event: types.Message | types.CallbackQuery,
                                  available_languages: list[str],
                                  room_number: int | None = None) -> None:
    """
    Language buttons. After the choice the user continues to the invitation
    of room_number, to the profile (from a button) or to the main menu.
    """
    source_menu = determine_source_menu(event, room_number)
    keyboard = generate_inline_keyboard(build_language_dict(available_languages, source_menu))
    # one text in all languages, built when the dictionaries are loaded
    text = get_redis_client().get("language_selection_message")

    if isinstance(event, types.CallbackQuery):
        await event.message.edit_text(text=text, reply_markup=keyboard)
    else:
        await event.answer(text=text, reply_markup=keyboard)


def determine_source_menu(event: types.Message | types.CallbackQuery,
                          room_number: int | None) -> str | None:
    if room_number:
        return f"inv_wlc_msg_{room_number}"
    if isinstance(event, types.CallbackQuery):
        return "profile_edit"
    return None


def build_language_dict(available_languages: list[str], source_menu: str | None) -> dict[str, str]:
    """button text -> callback data (``slct_lang_<lang>[_f_<source>]``)"""
    return {
        language.upper(): f"slct_lang_{language}_f_{source_menu}" if source_menu else f"slct_lang_{language}"
        for language in available_languages
    }


def get_source_to_next_callback(data: str) -> dict:
    """Parse language callback data into the language and where to continue."""
    match = LANGUAGE_CALLBACK_RE.fullmatch(data)
    if not match:
        return {"language": None, "source": "root_menu"}
    return {"language": match.group(1), "source": match.group(2) or "root_menu"}
