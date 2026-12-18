import logging

from aiogram import F, Router, types
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.formatting import SafeHtml, escape, format_html
from app.bot.filters.rooms import RoomAccess
from app.bot.keyborads.common import generate_inline_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.core.database.repo.rooms import RoomRepo

logger = logging.getLogger(__name__)

router = Router()


@router.callback_query(F.data.startswith('room_member-list'), RoomAccess('owner'))
async def members_list(callback: types.CallbackQuery,
                       session: AsyncSession,
                       lang: TranslationMainSchema,
                       room_number: int):
    return_back_button = lang.buttons.return_back_button
    keyboard_inline = generate_inline_keyboard(
        {
            return_back_button: f'room_menu_{room_number}'
        }
    )
    room = await RoomRepo(session).get(room_number)
    members = room.members

    message_text = format_html(lang.messages.rooms_menu.members.menu_msg,
        room_name=room.name,
        room_number=room_number,
        member_string=_generate_user_name_list(members, lang.formatter.name_is_not_specified)
    )

    await callback.message.edit_text(
        text=message_text,
        reply_markup=keyboard_inline,
    )


def _generate_user_name_list(members, unnamed: str = '?') -> SafeHtml:
    """unnamed is shown for a member with neither a first name nor a username."""
    member_string = ''
    for number, member in enumerate(members, start=1):
        username = escape(member.username)
        first_name = escape(member.first_name)
        last_name = escape(member.last_name)
        if first_name:
            if username and last_name:
                user_name = (f'@{username} - '
                             f'{first_name} {last_name}')
            elif username and not last_name:
                user_name = f'@{username} - {first_name}'
            elif not username and last_name:
                user_name = f'{first_name} {last_name}'

            else:
                user_name = first_name
        elif username:
            user_name = f'@{username}'
        else:
            user_name = escape(unnamed)

        member_string += (
            f'{number}) {user_name}\n')
    return SafeHtml(member_string)
