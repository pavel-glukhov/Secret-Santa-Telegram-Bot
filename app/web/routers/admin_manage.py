"""
The admin panel: one room, one user, the donations, and what an administrator
may do with them. Access is checked by admin_user, as for the rest of the API.

The readiness of a member says only what is missing, never the address, the
phone or the wish. The members are told about every change of their room
after the response is sent.
"""
import logging
from datetime import datetime, timezone

from aiogram.exceptions import TelegramAPIError
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Path, Query
from pydantic import AwareDatetime, BaseModel, Field

from app.bot.communication.result_mailing import MIN_PLAYERS
from app.bot.communication.telegram_messaging import broadcaster
from app.bot.dates import show_datetime
from app.bot.filters.admin import is_admin
from app.bot.formatting import format_html
from app.bot.handlers.donate import refund_donation, tell_donor_about_refund
from app.bot.handlers.game.startgame_main import set_draw
from app.bot.keyboards.common import generate_inline_keyboard
from app.bot.languages.loader import language_return_dataclass
from app.bot.loader import bot
from app.bot.readiness import missing_details
from app.bot.utils import to_user_timezone
from app.core.database.models import Donation, Room, User
from app.core.database.repo.admin_log import AdminLogRepo
from app.core.database.repo.admin_search import MAX_ROOM_NUMBER, MAX_USER_ID, AdminSearchRepo, full_name
from app.core.database.repo.contacts import ContactsRepo
from app.core.database.repo.game_result import GameResultRepo
from app.core.database.repo.rooms import RoomRepo
from app.core.database.repo.settings import CONTACTS_DAYS, SettingsRepo
from app.core.database.repo.stats import StatsRepo
from app.core.database.repo.users import UserRepo
from app.core.database.repo.wishes import WishRepo
from app.core.database.sessions import get_session
from app.core.redis import get_redis_client
from app.core.scheduler.operations import REMINDER, TaskScheduler, room_task_id
from app.web.routers.admin import Admin, Offset, admin_user, with_draw_time

logger = logging.getLogger(__name__)
router = APIRouter(prefix='/admin/api')

RoomNumber = Path(ge=1, le=MAX_ROOM_NUMBER)
UserId = Path(ge=1, le=MAX_USER_ID)


async def _room(session, number: int) -> Room:
    room = await RoomRepo(session).get(number)
    if room is None:
        raise HTTPException(status_code=404, detail='not_found')
    return room


async def _undrawn_room(session, number: int) -> Room:
    """After a draw nothing of the room may change: its results are out."""
    room = await _room(session, number)
    if await GameResultRepo(session).get_room_id_count(number) > 0:
        raise HTTPException(status_code=409, detail='drawn')
    return room


async def _open_room(session, number: int) -> Room:
    room = await _undrawn_room(session, number)
    if room.is_closed:
        raise HTTPException(status_code=409, detail='closed')
    return room


async def _notices(room: Room, users: list[User], key: str, draw_at: datetime | None = None) -> list[dict]:
    """The text messages.admin.<key> for each of the users, in their language and timezone."""
    notices = []
    for user in users:
        lang = await language_return_dataclass(get_redis_client(), user.language)
        values = {'draw_at': show_datetime(to_user_timezone(draw_at, user.timezone))} if draw_at else {}
        notices.append({
            'user_id': user.user_id,
            'text': format_html(getattr(lang.messages.admin, key), room_name=room.name, **values),
            'reply_markup': generate_inline_keyboard(
                {lang.buttons.room_menu.subscribe.to_room: f'room_menu_{room.number}'}),
        })
    return notices


def _send_later(background: BackgroundTasks, notices: list[dict]) -> None:
    if notices:
        background.add_task(broadcaster, notices)


# --- one room ---------------------------------------------------------------


@router.get('/rooms/{number}')
async def room_details(number: int = RoomNumber, admin: Admin = Depends(admin_user)) -> dict:
    async with get_session() as session:
        found = await AdminSearchRepo(session).room(number)
        if found is None:
            raise HTTPException(status_code=404, detail='not_found')
        room = await _room(session, number)
        wishes = await WishRepo(session).get_room_wishes(number)
        members = [{
            'user_id': member.user_id,
            'username': member.username,
            'name': full_name(member),
            'owner': member.user_id == room.owner_id,
            'plays': room.is_player(member.user_id),
            'active': member.is_active is not False,
            'banned': member.banned_at is not None,
            'missing': (missing_details(member, wishes.get(member.user_id), room.gifts_are_sent)
                        if room.is_player(member.user_id) else []),
        } for member in room.members]
    return {**with_draw_time([found])[0], 'min_players': MIN_PLAYERS, 'people': members}


class DrawIn(BaseModel):
    draw_at: AwareDatetime


@router.post('/rooms/{number}/draw')
async def move_draw(body: DrawIn, background: BackgroundTasks, number: int = RoomNumber,
                    admin: Admin = Depends(admin_user)) -> dict:
    """Schedule the draw or move it, by the rules the owner has in the bot."""
    # the server's timezone, like the times of the scheduler
    draw_at = body.draw_at.astimezone()
    if draw_at <= datetime.now(timezone.utc):
        raise HTTPException(status_code=422, detail='past')
    async with get_session() as session:
        room = await _open_room(session, number)
        if len(room.players) < MIN_PLAYERS:
            raise HTTPException(status_code=409, detail='few_players')
        owner = await session.get(User, room.owner_id) if room.owner_id else None
        draw_day = to_user_timezone(draw_at, owner.timezone if owner else None).date()
        _, notices = await set_draw(session, room, draw_at, draw_day, room.owner_id)
        # the owner is told the exact time, the members only the day
        notices += await _notices(room, [owner] if owner else [], 'room_draw_set', draw_at)
        await AdminLogRepo(session).add(admin.user_id, 'draw_set', number, draw_at.isoformat(timespec='minutes'))
    logger.info(f'Admin panel: [ID:{admin.user_id}] set the draw of the room [{number}] to {draw_at}')
    _send_later(background, notices)
    return {'draw_at': draw_at.isoformat()}


@router.post('/rooms/{number}/draw/cancel')
async def cancel_draw(background: BackgroundTasks, number: int = RoomNumber,
                      admin: Admin = Depends(admin_user)) -> dict:
    async with get_session() as session:
        room = await _open_room(session, number)
        if not TaskScheduler().get_task(number):
            raise HTTPException(status_code=409, detail='no_draw')
        # the database first: a draw without its job is restored while draw_at is set
        await RoomRepo(session).update(number, draw_at=None)
        TaskScheduler().remove_task(number)
        TaskScheduler().remove_task(room_task_id(number, REMINDER))
        notices = await _notices(room, room.members, 'room_draw_cancelled')
        await AdminLogRepo(session).add(admin.user_id, 'draw_cancel', number)
    logger.info(f'Admin panel: [ID:{admin.user_id}] cancelled the draw of the room [{number}]')
    _send_later(background, notices)
    return {}


@router.post('/rooms/{number}/close')
async def close_room(background: BackgroundTasks, number: int = RoomNumber,
                     admin: Admin = Depends(admin_user)) -> dict:
    """Close a room before its draw, as for lack of players: it can be opened again."""
    async with get_session() as session:
        room = await _open_room(session, number)
        await RoomRepo(session).update(number, is_closed=True, closed_at=datetime.now(timezone.utc), draw_at=None)
        TaskScheduler().remove_room_tasks(number)
        notices = await _notices(room, room.members, 'room_closed')
        await AdminLogRepo(session).add(admin.user_id, 'room_close', number)
    logger.info(f'Admin panel: [ID:{admin.user_id}] closed the room [{number}]')
    _send_later(background, notices)
    return {}


@router.post('/rooms/{number}/reopen')
async def reopen_room(background: BackgroundTasks, number: int = RoomNumber,
                      admin: Admin = Depends(admin_user)) -> dict:
    """The room limit of the owner is not checked: the administrator decides."""
    async with get_session() as session:
        room = await _undrawn_room(session, number)
        if not room.is_closed:
            raise HTTPException(status_code=409, detail='open')
        await RoomRepo(session).update(number, is_closed=False, closed_at=None)
        notices = await _notices(room, room.members, 'room_reopened')
        await AdminLogRepo(session).add(admin.user_id, 'room_reopen', number)
    logger.info(f'Admin panel: [ID:{admin.user_id}] reopened the room [{number}]')
    _send_later(background, notices)
    return {}


# --- one user ---------------------------------------------------------------


@router.get('/users/{user_id}')
async def user_details(user_id: int = UserId, admin: Admin = Depends(admin_user)) -> dict:
    async with get_session() as session:
        search = AdminSearchRepo(session)
        found = await search.user(user_id)
        if found is None:
            raise HTTPException(status_code=404, detail='not_found')
        return {**found, 'admin': await is_admin(session, user_id),
                'in_rooms': with_draw_time(await search.rooms_of(user_id))}


class BanIn(BaseModel):
    banned: bool


@router.post('/users/{user_id}/ban')
async def ban_user(body: BanIn, user_id: int = UserId, admin: Admin = Depends(admin_user)) -> dict:
    """Block the user or let them in again. An administrator cannot be blocked."""
    async with get_session() as session:
        if await UserRepo(session).get_user_or_none(user_id) is None:
            raise HTTPException(status_code=404, detail='not_found')
        if body.banned and await is_admin(session, user_id):
            raise HTTPException(status_code=409, detail='is_admin')
        await UserRepo(session).update_user(
            user_id, banned_at=datetime.now(timezone.utc) if body.banned else None)
        await AdminLogRepo(session).add(admin.user_id, 'ban' if body.banned else 'unban', user_id)
    logger.info(f'Admin panel: [ID:{admin.user_id}] {"blocked" if body.banned else "unblocked"} [ID:{user_id}]')
    return {'banned': body.banned}


# --- donations --------------------------------------------------------------


@router.get('/donations')
async def donations(offset: int = Offset, admin: Admin = Depends(admin_user)) -> list[dict]:
    async with get_session() as session:
        return await AdminSearchRepo(session).donations(offset=offset)


@router.post('/donations/{donation_id}/refund')
async def refund(background: BackgroundTasks, donation_id: int = Path(ge=1, le=MAX_ROOM_NUMBER),
                 admin: Admin = Depends(admin_user)) -> dict:
    async with get_session() as session:
        donation = await session.get(Donation, donation_id)
        if donation is None or donation.user_id is None:
            raise HTTPException(status_code=404, detail='not_found')
        if donation.refunded_at is not None:
            raise HTTPException(status_code=409, detail='refunded')
        try:
            await refund_donation(bot, session, donation, admin.user_id)
        except TelegramAPIError as e:
            raise HTTPException(status_code=502, detail='refund_failed') from e
        donor = await session.get(User, donation.user_id)
        background.add_task(tell_donor_about_refund, donor, donation.amount)
    return {}


# --- the log, the charts, the settings ---------------------------------------


@router.get('/log')
async def action_log(offset: int = Offset, admin: Admin = Depends(admin_user)) -> list[dict]:
    async with get_session() as session:
        return await AdminLogRepo(session).list(offset=offset)


@router.get('/charts')
async def charts(days: int = Query(default=30, ge=7, le=90), admin: Admin = Depends(admin_user)) -> list[dict]:
    async with get_session() as session:
        return await StatsRepo(session).by_day(days)


CONTACTS_DAYS_MAX = 3650


@router.get('/settings')
async def settings(admin: Admin = Depends(admin_user)) -> dict:
    async with get_session() as session:
        return {'contacts_days': await SettingsRepo(session).get_int(CONTACTS_DAYS)}


@router.get('/settings/contacts')
async def contacts_to_delete(days: int = Query(ge=0, le=CONTACTS_DAYS_MAX),
                             admin: Admin = Depends(admin_user)) -> dict:
    """How many users would lose the address and the phone the next night with this setting."""
    async with get_session() as session:
        return {'users': await ContactsRepo(session).count_old(days)}


class ContactsIn(BaseModel):
    days: int = Field(ge=0, le=CONTACTS_DAYS_MAX)


@router.post('/settings/contacts')
async def set_contacts_days(body: ContactsIn, admin: Admin = Depends(admin_user)) -> dict:
    """The address and the phone are deleted this many days after the last game; 0: never."""
    async with get_session() as session:
        await SettingsRepo(session).set(CONTACTS_DAYS, body.days)
        await AdminLogRepo(session).add(admin.user_id, 'contacts_days', details=body.days)
    logger.info(f'Admin panel: [ID:{admin.user_id}] set the deletion of the contacts to {body.days} days')
    return {'contacts_days': body.days}
