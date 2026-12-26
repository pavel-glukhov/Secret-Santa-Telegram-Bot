"""/metrics and /health as Prometheus sees them; the log of an update, of an error and of a job."""
import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from aiohttp import ClientSession
from aiohttp.test_utils import TestClient, TestServer
from prometheus_client.parser import text_string_to_metric_families
from sqlalchemy import update

from app.bot.communication import broadcast, telegram_messaging
from app.bot.communication.result_mailing import send_result_of_game
from app.core import health, logs
from app.core.database.models import Room, User
from app.core.database.repo.users import UserRepo
from app.core.logs import JsonFormatter
from app.core.scheduler import JobExecutor, scheduler
from app.core.scheduler.operations import JOB_NAMES, job_name
from app.runtimes import monitoring
from tests.factories import make_room, make_user

PLAYERS = (1001, 2002, 3003)
ROOM = 654321


@pytest.fixture
async def room(session):
    for user_id in PLAYERS:
        await make_user(session, user_id, language='eng', first_name=f'Player{user_id}')
    return await make_room(session, owner_id=PLAYERS[0], number=ROOM, members=PLAYERS[1:])


@pytest.fixture
async def prometheus(tg, monkeypatch):
    monkeypatch.setattr(health.instance_lock, 'held', True)
    async with TestClient(TestServer(monitoring.make_app())) as client:
        async def read() -> dict:
            answer = await client.get('/metrics')
            assert answer.status == 200
            assert answer.headers['Content-Type'].startswith('text/plain')
            return {(sample.name, *sample.labels.values()): sample.value
                    for family in text_string_to_metric_families(await answer.text()) for sample in family.samples}
        yield SimpleNamespace(read=read, client=client)


@pytest.fixture
def log_lines():
    """What the bot writes, formatted as in production."""
    lines = []

    class Collector(logging.Handler):
        def emit(self, record):
            lines.append(json.loads(self.format(record)))

    handler = Collector()
    handler.setFormatter(JsonFormatter())
    app_logger = logging.getLogger('app')
    level = app_logger.level
    app_logger.addHandler(handler)
    app_logger.setLevel(logging.INFO)
    yield lines
    app_logger.removeHandler(handler)
    app_logger.setLevel(level)
    logs.new_context()


async def test_the_state_of_the_bot(prometheus, session, room):
    now = datetime.now(timezone.utc)
    await session.execute(update(User).where(User.user_id == PLAYERS[1]).values(banned_at=now))
    await session.execute(update(Room).values(draw_at=now - timedelta(minutes=4)))
    await session.commit()
    values = await prometheus.read()
    assert values['santa_service_up', 'postgres'] == values['santa_service_up', 'redis'] == 1
    assert values['santa_instance_lock_held',] == 1
    assert (values['santa_users', 'active'], values['santa_users', 'unreachable']) == (2, 1)
    assert (values['santa_rooms', 'open'], values['santa_rooms', 'closed']) == (1, 0)
    assert values['santa_draws_overdue',] == 0
    await session.execute(update(Room).values(draw_at=now - timedelta(minutes=6)))
    await session.commit()
    assert (await prometheus.read())['santa_draws_overdue',] == 1


async def test_a_draw_is_counted_with_its_messages_and_its_lost_result(prometheus, room, tg):
    before = await prometheus.read()
    tg.api.unreachable.add(PLAYERS[1])
    await send_result_of_game(room_number=ROOM)
    after = await prometheus.read()

    def grew(*key):
        return after[key] - before[key]

    assert grew('santa_draws_total', 'held') == 1
    assert grew('santa_messages_total', 'delivered') >= 2
    assert grew('santa_messages_total', 'failed') == 1
    assert after['santa_results_undelivered',] == 1


async def test_a_service_that_is_down(prometheus, monkeypatch):
    async def down(timeout=0):
        return {'postgres': 'OSError', 'redis': 'ConnectionError'}

    monkeypatch.setattr(health, 'service_problems', down)
    monkeypatch.setattr(monitoring, 'service_problems', down)
    values = await prometheus.read()
    assert values['santa_service_up', 'postgres'] == values['santa_service_up', 'redis'] == 0
    # not the numbers of the time when the database answered
    assert values['santa_users', 'active'] != values['santa_users', 'active']
    assert values['santa_jobs_scheduled', 'draw'] != values['santa_jobs_scheduled', 'draw']
    answer = await prometheus.client.get('/health')
    assert answer.status == 503
    assert (await answer.json())['checks'] == {
        'postgres': 'OSError', 'redis': 'ConnectionError', 'instance_lock': 'ok'}


async def test_nothing_personal_in_the_metrics(prometheus, room, tg):
    await tg.send(PLAYERS[0], '/start')
    text = await (await prometheus.client.get('/metrics')).text()
    assert str(ROOM) not in text
    assert 'Player' not in text


async def test_an_update_is_measured_and_its_log_names_the_user(prometheus, tg, log_lines):
    before = (await prometheus.read()).get(('santa_update_seconds_count', 'message'), 0)
    tg.user(555)
    await tg.send(555, '/start')
    assert (await prometheus.read())['santa_update_seconds_count', 'message'] == before + 1
    created = next(line for line in log_lines if 'has been created' in line['message'])
    assert created['user_id'] == 555 and created['update_id']


@pytest.mark.bot_errors_expected
async def test_an_unhandled_error_is_counted_and_named(prometheus, tg, log_lines, monkeypatch):
    before = (await prometheus.read())['santa_unhandled_errors_total',]
    tg.user(556)
    monkeypatch.setattr(UserRepo, 'get_user_or_none', None)
    await tg.send(556, '/start')
    assert (await prometheus.read())['santa_unhandled_errors_total',] == before + 1
    error = next(line for line in log_lines if line['level'] == 'ERROR')
    assert (error['user_id'], 'Traceback' in error['exception']) == (556, True)


async def test_a_job_does_not_take_over_the_user_whose_update_woke_the_scheduler(monkeypatch):
    seen = {}

    async def job():
        seen.update(logs.context())

    executor = JobExecutor()
    executor.start(SimpleNamespace(_eventloop=asyncio.get_running_loop(), _create_lock=scheduler._create_lock,
                                   _dispatch_event=lambda event: None), 'default')
    logs.new_context(update_id=1, user_id=42)
    now = datetime.now(timezone.utc)
    executor.submit_job(SimpleNamespace(id='123456', func=job, args=(), kwargs={}, max_instances=1,
                                        misfire_grace_time=None, _jobstore_alias='default'), [now])
    await asyncio.sleep(0.05)
    assert seen == {'job': '123456'}
    assert logs.context() == {'update_id': 1, 'user_id': 42}
    logs.new_context()


@pytest.mark.parametrize('job_id, name', [
    ('123456', 'draw'), ('123456-reminder', 'reminder'), ('123456-followup', 'followup'),
    ('draw-recovery', 'draw-recovery'), ('123456-new', 'other'), ('something', 'other')])
def test_the_name_of_a_job_has_no_room_in_it(job_id, name):
    assert job_name(job_id) == name


def test_the_periodic_jobs_are_known():
    from app.bot.communication import contacts_cleanup, draw_recovery, group_cards
    assert {contacts_cleanup.JOB_ID, draw_recovery.JOB_ID, group_cards.JOB_ID} <= set(JOB_NAMES)


async def test_a_failed_broadcast_leaves_a_trace(tg, log_lines, monkeypatch):
    async def fail(*args, **kwargs):
        raise ConnectionError('Redis is gone')

    monkeypatch.setattr(broadcast, 'send_message', fail)
    assert broadcast.start_broadcast(1, 'eng', [2], 'text')
    await asyncio.gather(*broadcast.tasks, return_exceptions=True)
    await asyncio.sleep(0)
    error = next(line for line in log_lines if line['level'] == 'ERROR')
    assert 'interrupted' in error['message'] and 'Redis is gone' in error['exception']


async def test_the_text_of_a_message_is_not_written_to_the_log(log_lines):
    await telegram_messaging.send_many([{'text': 'my address'}, 'my phone'])
    assert len(log_lines) == 3
    assert 'my address' not in str(log_lines) and 'my phone' not in str(log_lines)


def _config(enabled, port):
    return SimpleNamespace(metrics=SimpleNamespace(enabled=enabled, port=port))


async def test_off_by_default_and_on_with_the_setting(unused_tcp_port, db_engine, redis_server, running_scheduler):
    from app.core.config.app_config import load_config
    assert load_config().metrics.enabled is False
    await monitoring.start(_config(False, unused_tcp_port))
    assert monitoring._runner is None
    await monitoring.start(_config(True, unused_tcp_port))
    try:
        async with ClientSession() as http, http.get(f'http://127.0.0.1:{unused_tcp_port}/metrics') as answer:
            assert answer.status == 200
    finally:
        await monitoring.stop()
    assert monitoring._runner is None


async def test_a_port_in_use_does_not_stop_the_bot(monkeypatch, log_lines):
    async def in_use(self):
        raise OSError(98, 'Address already in use')

    monkeypatch.setattr(monitoring.web.TCPSite, 'start', in_use)
    await monitoring.start(_config(True, 9464))
    assert monitoring._runner is None
    assert 'Address already in use' in log_lines[-1]['message']
