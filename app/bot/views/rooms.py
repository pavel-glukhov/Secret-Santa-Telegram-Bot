"""The menu of a room as a member sees it: the text and the buttons, for an open and for a closed room."""
from aiogram.types import InlineKeyboardMarkup
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.dates import show_date
from app.bot.formatters import (delivery_mode_line, exchange_date_line, get_full_name, profile_information_formatter,
                                recipient_name_line)
from app.bot.formatting import format_html
from app.bot.keyboards.common import generate_inline_keyboard
from app.bot.languages.schemes import TranslationMainSchema
from app.bot.links import invitation_url
from app.bot.utils import to_user_timezone
from app.core.database.models import GameResult, Room
from app.core.database.repo.game_result import GameResultRepo
from app.core.database.repo.users import UserRepo
from app.core.scheduler.operations import TaskScheduler
from app.services.room_pin import pin_of

# the text and the buttons ({text: callback data}) of a part of the menu
Part = tuple[str, dict]


async def open_room_view(room: Room, user_id: int, session: AsyncSession,
                         lang: TranslationMainSchema) -> tuple[str, InlineKeyboardMarkup]:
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
        text += format_html(texts.text_control_room_url, room_url=invitation_url(room.number, room.join_key))
        text += f'{texts.share_warning}\n\n'
        if room.has_pin:
            text += format_html(texts.text_control_room_pin, pin=pin_of(room) or '—')
    organizes = not room.is_player(user_id)
    if organizes:
        text += texts.organizer_line
    if draw_task:
        user = await UserRepo(session).get_user_or_none(user_id)
        draw_date = to_user_timezone(draw_task.next_run_time, user.timezone if user else None)
        text += format_html(texts.text_control_room_scheduler, next_time_run=show_date(draw_date))
    else:
        text += texts.text_control_room_not_scheduler
    if exchange := exchange_date_line(room, lang):
        text += f'\n{exchange}'

    keyboard = {}
    if is_owner:
        invite_text = lang.messages.rooms_menu.subscribe.invited_from_room_menu.format(
            room_url=invitation_url(room.number, room.join_key))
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


async def closed_room_view(room: Room, user_id: int, session: AsyncSession,
                           lang: TranslationMainSchema) -> tuple[str, InlineKeyboardMarkup]:
    """A closed room either had a draw or was closed for lack of players."""
    results = GameResultRepo(session)
    if await results.has_draw(room.number):
        text, keyboard = await _game(room, user_id, results, lang)
        if exchange := exchange_date_line(room, lang):
            text += f'\n\n{exchange}'
        if room.owner_id == user_id:
            owner_text, owner_keyboard = await _progress(room, results, lang)
            text += f'\n\n{owner_text}'
            keyboard |= owner_keyboard
    else:
        text, keyboard = _closed_without_draw(room, user_id, lang)
    keyboard[lang.buttons.return_back_button] = 'root_menu'
    return text, generate_inline_keyboard(keyboard)


def _closed_without_draw(room: Room, user_id: int, lang: TranslationMainSchema) -> Part:
    buttons = lang.buttons.room_menu.user_room_buttons
    texts = lang.messages.rooms_menu.main
    text = format_html(texts.room_closed_uns, room_number=room.number)
    if room.owner_id != user_id:
        return text, {}
    return text + texts.room_closed_uns_for_own, {
        buttons.room_activate: f'room_activate_{room.number}',
        buttons.configuration: f'room_config_{room.number}',
    }


async def _game(room: Room, user_id: int, results: GameResultRepo, lang: TranslationMainSchema) -> Part:
    """The user's own part in the game after the draw."""
    texts = lang.messages.rooms_menu.main
    if not room.is_player(user_id):
        return format_html(texts.room_closed_organizer, room_number=room.number), {}
    given = await results.get_given(room.number, user_id)
    if given is None or given.recipient is None:
        # A member the bot could not reach at the draw time took no part in it.
        return format_html(texts.room_closed_not_participant, room_number=room.number), {}

    received = await results.get_received(room.number, user_id)
    recipient_information = (profile_information_formatter(given.recipient, lang) if room.gifts_are_sent
                             else recipient_name_line(given.recipient, lang))
    text = format_html(texts.room_closed_suc, user_information=recipient_information)
    if marks := _gift_marks(room, given, received, lang):
        text += '\n\n' + '\n'.join(marks)
    return text, _gift_buttons(room, given, received, lang)


def _gift_marks(room: Room, given: GameResult, received: GameResult | None,
                lang: TranslationMainSchema) -> list[str]:
    """What has happened to the gift the user gives and to the one they get."""
    status = lang.messages.rooms_menu.gift_status
    marks = []
    if given.sent_at:
        marks.append(status.sent_mark_mail if room.gifts_are_sent else status.sent_mark_in_person)
    if given.tracking:
        marks.append(format_html(status.track_line, tracking=given.tracking))
    if received is None:
        return marks
    if received.received_at:
        marks.append(status.received_mark)
    elif received.tracking:
        marks.append(format_html(status.track_line_to_you, tracking=received.tracking))
    if room.revealed_at and received.sender:
        marks.append(format_html(status.your_santa,
                                 name=get_full_name(received.sender) or lang.formatter.name_is_not_specified))
    if received.thanked_at:
        marks.append(status.thanked_mark)
    return marks


def _gift_buttons(room: Room, given: GameResult, received: GameResult | None, lang: TranslationMainSchema) -> dict:
    buttons = lang.buttons.room_menu.user_room_buttons
    number = room.number
    keyboard = {buttons.room_closed_con_san: f'room_closed-con-san_{number}',
                buttons.room_closed_con_rec: f'room_closed-con-rec_{number}'}
    if not given.sent_at:
        sent = buttons.gift_sent_mail if room.gifts_are_sent else buttons.gift_sent_in_person
        keyboard[sent] = f'room_gift-sent_{number}'
    if received and not received.received_at:
        keyboard[buttons.gift_received] = f'room_gift-received_{number}'
    if can_track(given, room):
        keyboard[buttons.track_change if given.tracking else buttons.track_add] = f'room_track_{number}'
    if received and can_thank_santa(received, room):
        keyboard[buttons.thank_santa] = f'room_thank-santa_{number}'
    if can_undo_sent(given):
        undo = buttons.gift_sent_undo_mail if room.gifts_are_sent else buttons.gift_sent_undo_in_person
        keyboard[undo] = f'room_gift-sent-undo_{number}'
    if received and can_undo_received(received):
        keyboard[buttons.gift_received_undo] = f'room_gift-received-undo_{number}'
    return keyboard


async def _progress(room: Room, results: GameResultRepo, lang: TranslationMainSchema) -> Part:
    """For the owner: how many gifts are on their way, without names."""
    buttons = lang.buttons.room_menu.user_room_buttons
    status = lang.messages.rooms_menu.gift_status
    total, sent, received = await results.gift_progress(room.number)
    text = format_html(status.progress_mail if room.gifts_are_sent else status.progress_in_person,
                       total=total, sent=sent, received=received)
    if waiting := await results.undelivered_count(room.number):
        text += '\n' + format_html(status.results_waiting, count=waiting)
    keyboard = {}
    if room.revealed_at:
        text += '\n' + status.revealed_mark
    else:
        keyboard[buttons.reveal] = f'room_reveal_{room.number}'
    keyboard[buttons.play_again] = f'room_play-again_{room.number}'
    return text, keyboard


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
