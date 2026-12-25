"""
The admin panel: a Telegram Mini App opened by /admin (webhook mode only).

The page at /admin is static; it calls the JSON API below with the init data
Telegram gives the Mini App (header X-Telegram-Init-Data). The API checks its
signature with the bot token, its age, and that the user is an administrator
(TELEGRAM_CHAT_ID or a superuser). No address, phone, wish or pair is served.
"""
import html
import json
import logging
import time
from pathlib import Path

from aiogram.utils.web_app import WebAppInitData, safe_parse_webapp_init_data
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from app.bot import status as bot_status
from app.bot.communication import broadcast
from app.bot.filters.admin import is_admin
from app.core.config.app_config import load_config
from app.core.database.repo.admin_log import AdminLogRepo
from app.core.database.repo.admin_search import AdminSearchRepo
from app.core.database.repo.stats import StatsRepo
from app.core.database.repo.users import UserRepo
from app.core.database.sessions import get_session
from app.core.scheduler.operations import TaskScheduler

logger = logging.getLogger(__name__)
router = APIRouter(prefix='/admin')

APP_DIR = Path(__file__).parents[1] / 'admin_app'
# init data older than this is refused: a leaked one does not open the panel for long
INIT_DATA_MAX_AGE = 24 * 60 * 60
MESSAGE_MAX_LENGTH = 4096
QUERY_MAX_LENGTH = 64
# how many found users, rooms or donations the page has already
Offset = Query(default=0, ge=0, le=1_000_000)
PAGE_HEADERS = {
    'Content-Security-Policy': ("default-src 'none'; script-src 'self' https://telegram.org; "
                                "style-src 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; "
                                "frame-ancestors https://web.telegram.org https://*.telegram.org"),
    'Referrer-Policy': 'no-referrer',
    'X-Content-Type-Options': 'nosniff',
    'Cache-Control': 'no-store',
}


class Admin(BaseModel):
    user_id: int
    language: str | None


def parse_init_data(init_data: str, now: float | None = None) -> WebAppInitData:
    """The init data of the Mini App, signed with the bot token and fresh; ValueError otherwise."""
    data = safe_parse_webapp_init_data(load_config().bot.token, init_data)
    if data.user is None:
        raise ValueError('No user in the init data')
    age = (now or time.time()) - data.auth_date.timestamp()
    if age > INIT_DATA_MAX_AGE:
        raise ValueError('The init data is too old')
    return data


async def admin_user(x_telegram_init_data: str = Header(default='')) -> Admin:
    try:
        data = parse_init_data(x_telegram_init_data)
    except ValueError as e:
        logger.warning(f'Admin panel: init data refused: {e}')
        raise HTTPException(status_code=401, detail='Open the panel from the bot') from e
    async with get_session() as session:
        if not await is_admin(session, data.user.id):
            logger.warning(f'Admin panel: [ID:{data.user.id}] is not an administrator')
            raise HTTPException(status_code=403, detail='For the administrators only')
        language = await UserRepo(session).get_user_language(data.user.id)
    return Admin(user_id=data.user.id, language=language or data.user.language_code)


def with_draw_time(found: list[dict]) -> list[dict]:
    """The rooms with draw_at, the time of the scheduled draw or None."""
    tasks = TaskScheduler()
    for room in found:
        job = tasks.get_task(room['number'])
        room['draw_at'] = job.next_run_time.isoformat() if job and job.next_run_time else None
    return found


@router.get('', include_in_schema=False)
@router.get('/', include_in_schema=False)
async def page() -> FileResponse:
    return FileResponse(APP_DIR / 'index.html', media_type='text/html', headers=PAGE_HEADERS)


@router.get('/texts.js', include_in_schema=False)
async def texts() -> Response:
    """The texts of the page: admin_app/texts/<language>.json, all at once."""
    languages = {file.stem: json.loads(file.read_text(encoding='utf-8'))
                 for file in sorted((APP_DIR / 'texts').glob('*.json'))}
    return Response(f'"use strict";\nconst TEXTS = {json.dumps(languages, ensure_ascii=False)};\n',
                    media_type='text/javascript', headers=PAGE_HEADERS)


@router.get('/app.js', include_in_schema=False)
async def script() -> FileResponse:
    return FileResponse(APP_DIR / 'app.js', media_type='text/javascript', headers=PAGE_HEADERS)


@router.get('/api/overview')
async def overview(admin: Admin = Depends(admin_user)) -> dict:
    async with get_session() as session:
        stats = await StatsRepo(session).collect()
        state = await bot_status.collect(session)
    running = broadcast.progress()
    return {
        'admin': admin.model_dump(),
        'stats': stats,
        'status': state,
        'broadcast': ({'status': running['status'], 'total': running['total'], 'left': running['left'],
                       'delivered': running['delivered'], 'blocked': running['blocked'],
                       'failed': running['failed']} if running else None),
    }


@router.get('/api/users')
async def users(q: str = '', offset: int = Offset, admin: Admin = Depends(admin_user)) -> list[dict]:
    async with get_session() as session:
        return await AdminSearchRepo(session).users(q[:QUERY_MAX_LENGTH], offset=offset)


@router.get('/api/rooms')
async def rooms(q: str = '', offset: int = Offset, admin: Admin = Depends(admin_user)) -> list[dict]:
    async with get_session() as session:
        found = await AdminSearchRepo(session).rooms(q[:QUERY_MAX_LENGTH], offset=offset)
    return with_draw_time(found)


class BroadcastIn(BaseModel):
    text: str


@router.post('/api/broadcast')
async def start_broadcast(body: BroadcastIn, admin: Admin = Depends(admin_user)) -> dict:
    """The text is sent as plain text: what the administrator typed is what the users see."""
    text = html.escape(body.text.strip(), quote=False)
    if not text:
        raise HTTPException(status_code=422, detail='empty')
    if len(text) > MESSAGE_MAX_LENGTH:
        raise HTTPException(status_code=422, detail='too_long')
    async with get_session() as session:
        user_ids = await StatsRepo(session).active_user_ids()
    if not user_ids:
        raise HTTPException(status_code=422, detail='nobody')
    if not broadcast.start_broadcast(admin.user_id, admin.language, user_ids, text):
        raise HTTPException(status_code=409, detail='running')
    async with get_session() as session:
        await AdminLogRepo(session).add(admin.user_id, 'broadcast', details=len(user_ids))
    logger.info(f'Admin panel: [ID:{admin.user_id}] started a broadcast to {len(user_ids)} users')
    return {'total': len(user_ids)}


@router.post('/api/broadcast/stop')
async def stop_broadcast(admin: Admin = Depends(admin_user)) -> dict:
    stopping = broadcast.stop_broadcast()
    if stopping:
        async with get_session() as session:
            await AdminLogRepo(session).add(admin.user_id, 'broadcast_stop')
    return {'stopping': stopping}
