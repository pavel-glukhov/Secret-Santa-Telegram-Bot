import io
import logging

import segno
from aiogram import Router, types
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.filters.rooms import RoomAccess, room_action
from app.bot.dates import show_date
from app.bot.formatting import format_html
from app.bot.handlers.formatters import (delivery_mode_line, exchange_date_line, get_full_name,
                                        profile_information_formatter, recipient_name_line)
from app.bot.keyboards.common import generate_inline_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.utils import to_user_timezone
from app.core.config.app_config import load_config
from app.core.database.models import GameResult, Room
from app.core.database.repo.game_result import GameResultRepo
from app.core.database.repo.rooms import RoomRepo
from app.core.database.repo.users import UserRepo
from app.core.scheduler.operations import TaskScheduler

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

    if room.is_closed:
        text, keyboard = await closed_room_view(room, user_id, session, lang)
    else:
        text, keyboard = await _open_room_view(room, user_id, session, lang)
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
    url = invitation_url(room_number)
    await callback.message.answer_photo(
        photo=types.BufferedInputFile(qr_png(url), filename=f'room_{room_number}.png'),
        caption=format_html(lang.messages.rooms_menu.main.qr_caption, room_name=room.name, url=url))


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


def invitation_url(room_number: int) -> str:
    return f'https://t.me/{load_config().bot.telegram_login}?start=room_{room_number}'


def group_url(room_number: int) -> str:
    """Telegram asks for a group, adds the bot to it and sends /start group_<number> there."""
    return f'https://t.me/{load_config().bot.telegram_login}?startgroup=group_{room_number}'


async def _open_room_view(room: Room,
                          user_id: int,
                          session: AsyncSession,
                          lang: TranslationMainSchema) -> tuple[str, types.InlineKeyboardMarkup]:
    buttons = lang.buttons.room_menu.user_room_buttons
    texts = lang.messages.rooms_menu.main
    is_owner = room.owner_id == user_id
    draw_task = TaskScheduler().get_task(room.number)

    text = format_html(texts.text_control_room,
                       room_name=room.name,
                       room_number=room.number,
                       room_budget=room.budget,
                       delivery_mode=delivery_mode_line(room, lang))
    if is_owner:
        text += format_html(texts.text_control_room_url, room_url=invitation_url(room.number))
    organizes = not room.is_player(user_id)
    if organizes:
        text += texts.organizer_line
    if draw_task:
        user = await UserRepo(session).get_user_or_none(user_id)
        draw_date = to_user_timezone(draw_task.next_run_time, user.timezone if user else None)
        text += format_html(texts.text_control_room_scheduler,
                            next_time_run=show_date(draw_date))
    else:
        text += texts.text_control_room_not_scheduler
    if exchange := exchange_date_line(room, lang):
        text += f'\n{exchange}'

    keyboard = {}
    if is_owner:
        invite_text = lang.messages.rooms_menu.subscribe.invited_from_room_menu.format(
            room_url=invitation_url(room.number))
        keyboard.update({
            buttons.started_game if draw_task else buttons.start_game: f'room_start-game_{room.number}',
            buttons.room_member_list: f'room_member-list_{room.number}',
            buttons.invite_friend: {'is_invite': True, 'query': invite_text},
            buttons.invite_group: f'room_group_{room.number}',
            buttons.invite_qr: f'room_qr_{room.number}',
            buttons.configuration: f'room_config_{room.number}',
        })
    if not organizes:
        keyboard[buttons.room_show_wish] = f'room_show-wish_{room.number}'
    if not is_owner:
        keyboard[buttons.room_exit] = f'room_exit_{room.number}'
    keyboard[lang.buttons.return_back_button] = 'root_menu'
    return text, generate_inline_keyboard(keyboard)


def can_thank_santa(received: GameResult, room: Room) -> bool:
    """Once, when the gift is marked as received or the Santas are revealed."""
    return (received.sender is not None and received.thanked_at is None
            and (received.received_at is not None or room.revealed_at is not None))


def can_undo_sent(given: GameResult) -> bool:
    """Until the recipient has the gift."""
    return given.sent_at is not None and given.received_at is None


def can_undo_received(received: GameResult) -> bool:
    """Until the Santa was thanked for the gift."""
    return received.received_at is not None and received.thanked_at is None


def can_track(given: GameResult, room: Room) -> bool:
    """A gift that goes by post and has not come yet."""
    return room.gifts_are_sent and given.received_at is None and given.recipient_id is not None


async def closed_room_view(room: Room,
                            user_id: int,
                            session: AsyncSession,
                            lang: TranslationMainSchema) -> tuple[str, types.InlineKeyboardMarkup]:
    """A closed room either had a draw or was closed for lack of players."""
    buttons = lang.buttons.room_menu.user_room_buttons
    texts = lang.messages.rooms_menu.main
    results = GameResultRepo(session)

    if await results.get_room_id_count(room_id=room.number) <= 0:
        text = format_html(texts.room_closed_uns, room_number=room.number)
        keyboard = {}
        if room.owner_id == user_id:
            text += texts.room_closed_uns_for_own
            keyboard = {
                buttons.room_activate: f'room_activate_{room.number}',
                buttons.configuration: f'room_config_{room.number}',
            }
        keyboard[lang.buttons.return_back_button] = 'root_menu'
        return text, generate_inline_keyboard(keyboard)

    status = lang.messages.rooms_menu.gift_status
    given = await results.get_given(room.number, user_id)
    received = await results.get_received(room.number, user_id)
    keyboard = {}
    if not room.is_player(user_id):
        text = format_html(texts.room_closed_organizer, room_number=room.number)
    elif given is None or given.recipient is None:
        # A member the bot could not reach at the draw time took no part in it.
        text = format_html(texts.room_closed_not_participant, room_number=room.number)
    else:
        recipient = given.recipient
        recipient_information = (profile_information_formatter(recipient, lang) if room.gifts_are_sent
                                 else recipient_name_line(recipient, lang))
        text = format_html(texts.room_closed_suc, user_information=recipient_information)
        marks = []
        if given.sent_at:
            marks.append(status.sent_mark_mail if room.gifts_are_sent else status.sent_mark_in_person)
        if given.tracking:
            marks.append(format_html(status.track_line, tracking=given.tracking))
        if received and received.received_at:
            marks.append(status.received_mark)
        elif received and received.tracking:
            marks.append(format_html(status.track_line_to_you, tracking=received.tracking))
        if room.revealed_at and received and received.sender:
            marks.append(format_html(status.your_santa,
                                     name=get_full_name(received.sender) or lang.formatter.name_is_not_specified))
        if received and received.thanked_at:
            marks.append(status.thanked_mark)
        if marks:
            text += '\n\n' + '\n'.join(marks)
        keyboard[buttons.room_closed_con_san] = f'room_closed-con-san_{room.number}'
        keyboard[buttons.room_closed_con_rec] = f'room_closed-con-rec_{room.number}'
        if not given.sent_at:
            keyboard[buttons.gift_sent_mail if room.gifts_are_sent
                     else buttons.gift_sent_in_person] = f'room_gift-sent_{room.number}'
        if received and not received.received_at:
            keyboard[buttons.gift_received] = f'room_gift-received_{room.number}'
        if can_track(given, room):
            keyboard[buttons.track_change if given.tracking else buttons.track_add] = f'room_track_{room.number}'
        if received and can_thank_santa(received, room):
            keyboard[buttons.thank_santa] = f'room_thank-santa_{room.number}'
        if can_undo_sent(given):
            keyboard[buttons.gift_sent_undo_mail if room.gifts_are_sent
                     else buttons.gift_sent_undo_in_person] = f'room_gift-sent-undo_{room.number}'
        if received and can_undo_received(received):
            keyboard[buttons.gift_received_undo] = f'room_gift-received-undo_{room.number}'

    if exchange := exchange_date_line(room, lang):
        text += f'\n\n{exchange}'
    if room.owner_id == user_id:
        total, sent, got = await results.gift_progress(room.number)
        text += '\n\n' + format_html(status.progress_mail if room.gifts_are_sent else status.progress_in_person,
                                     total=total, sent=sent, received=got)
        if waiting := await results.undelivered_count(room.number):
            text += '\n' + format_html(status.results_waiting, count=waiting)
        if room.revealed_at:
            text += '\n' + status.revealed_mark
        else:
            keyboard[buttons.reveal] = f'room_reveal_{room.number}'
        keyboard[buttons.play_again] = f'room_play-again_{room.number}'
    keyboard[lang.buttons.return_back_button] = 'root_menu'
    return text, generate_inline_keyboard(keyboard)
