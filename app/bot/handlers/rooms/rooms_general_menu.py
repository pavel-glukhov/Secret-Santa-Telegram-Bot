import io
import logging

import segno
from aiogram import Router, types
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.filters.rooms import RoomAccess, room_action
from app.bot.formatting import format_html
from app.bot.keyboards.common import generate_inline_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.links import group_url, invitation_url
from app.bot.views.rooms import closed_room_view, open_room_view
from app.core.database.repo.rooms import RoomRepo

logger = logging.getLogger(__name__)
router = Router()


@router.callback_query(room_action('menu'), RoomAccess('member'))
async def my_room(callback: types.CallbackQuery,
                  session: AsyncSession,
                  lang: TranslationMainSchema,
                  room_number: int):
    await show_room_menu(callback, session, lang, room_number)


async def show_room_menu(callback: types.CallbackQuery,
                         session: AsyncSession,
                         lang: TranslationMainSchema,
                         room_number: int) -> None:
    """Room menu for the user who pressed the button: open or finished room."""
    user_id = callback.from_user.id
    room = await RoomRepo(session).get(room_number)

    view = closed_room_view if room.is_closed else open_room_view
    text, keyboard = await view(room, user_id, session, lang)
    await callback.message.edit_text(text=text, reply_markup=keyboard)


@router.callback_query(room_action('qr'), RoomAccess('owner'))
async def invitation_qr(callback: types.CallbackQuery,
                        session: AsyncSession,
                        lang: TranslationMainSchema,
                        room_number: int):
    """The invitation link as a picture to print or show; the room menu stays as it is."""
    room = await RoomRepo(session).get(room_number)
    if room.is_closed:
        return await show_room_menu(callback, session, lang, room_number)
    url = invitation_url(room_number, room.join_key)
    texts = lang.messages.rooms_menu.main
    await callback.message.answer_photo(
        photo=types.BufferedInputFile(qr_png(url), filename=f'room_{room_number}.png'),
        caption=f'{format_html(texts.qr_caption, room_name=room.name, url=url)}\n\n{texts.share_warning}')


@router.callback_query(room_action('group'), RoomAccess('owner'))
async def invitation_group(callback: types.CallbackQuery,
                           session: AsyncSession,
                           lang: TranslationMainSchema,
                           room_number: int):
    """What the card in a group shows, and the button that opens the choice of the group in Telegram."""
    if (await RoomRepo(session).get(room_number)).is_closed:
        return await show_room_menu(callback, session, lang, room_number)
    await callback.message.edit_text(
        text=lang.messages.rooms_menu.group_card.about,
        reply_markup=generate_inline_keyboard({
            lang.buttons.room_menu.user_room_buttons.group_choose: {'url': group_url(room_number)},
            lang.buttons.return_back_button: f'room_menu_{room_number}',
        }))


def qr_png(text: str) -> bytes:
    picture = io.BytesIO()
    # quiet zone of 4 modules, as the standard asks; "m" survives a slightly damaged print
    segno.make(text, error='m', micro=False).save(picture, kind='png', scale=12, border=4)
    return picture.getvalue()
