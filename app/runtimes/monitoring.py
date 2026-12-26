"""
/metrics for Prometheus and /health on a port of their own, in both modes (METRICS_ENABLED in .env).

Not a part of the webhook application: that one faces the internet through Caddy and does not exist in polling mode.
"""
import asyncio
import logging
import math

from aiohttp import web
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

from app import __version__
from app.core import metrics, runtime
from app.core.config.app_config import AppConfig
from app.core.database.repo.stats import StatsRepo
from app.core.database.sessions import get_session
from app.core.health import SERVICES, health_report, instance_lock, service_problems
from app.core.scheduler.operations import JOB_NAMES, TaskScheduler, job_name

logger = logging.getLogger(__name__)

COLLECT_TIMEOUT = 5

_runner: web.AppRunner | None = None
_collecting = asyncio.Lock()


async def collect() -> None:
    """The values that are read when Prometheus asks. What cannot be read becomes NaN, not an old value."""
    problems = await service_problems()
    for service in SERVICES:
        metrics.SERVICE_UP.labels(service).set(service not in problems)
    metrics.LOCK_HELD.set(instance_lock.held)
    metrics.INFO.labels(__version__, 'webhook' if runtime.webhook else 'polling').set(1)

    state = None
    if 'postgres' not in problems:
        try:
            state = await asyncio.wait_for(_database_state(), COLLECT_TIMEOUT)
        except (TimeoutError, SQLAlchemyError, OSError) as e:
            logger.warning(f'Metrics: the state of the database was not read: {type(e).__name__}')
    state = state or dict.fromkeys(('users_active', 'users_unreachable', 'rooms_open', 'rooms_closed',
                                    'draws_overdue', 'results_undelivered'), math.nan)
    metrics.USERS.labels('active').set(state['users_active'])
    metrics.USERS.labels('unreachable').set(state['users_unreachable'])
    metrics.ROOMS.labels('open').set(state['rooms_open'])
    metrics.ROOMS.labels('closed').set(state['rooms_closed'])
    metrics.DRAWS_OVERDUE.set(state['draws_overdue'])
    metrics.RESULTS_UNDELIVERED.set(state['results_undelivered'])

    jobs = dict.fromkeys(JOB_NAMES, math.nan)
    if 'redis' not in problems:
        try:
            names = [job_name(job.id) for job in await asyncio.to_thread(TaskScheduler().get_all_tasks)]
            jobs = {name: names.count(name) for name in {*JOB_NAMES, *names}}
        except RedisError as e:
            logger.warning(f'Metrics: the jobs were not read: {type(e).__name__}')
    for name, count in jobs.items():
        metrics.JOBS_SCHEDULED.labels(name).set(count)


async def _database_state() -> dict[str, int]:
    async with get_session() as session:
        return await StatsRepo(session).state()


async def _metrics(request: web.Request) -> web.Response:
    async with _collecting:
        await collect()
        body = generate_latest()
    return web.Response(body=body, headers={'Content-Type': CONTENT_TYPE_LATEST})


async def _health(request: web.Request) -> web.Response:
    healthy, report = await health_report()
    return web.json_response(report, status=200 if healthy else 503)


def make_app() -> web.Application:
    app = web.Application()
    app.add_routes([web.get('/metrics', _metrics), web.get('/health', _health)])
    return app


async def start(config: AppConfig) -> None:
    """The bot works without its monitoring: a port in use is logged and nothing more."""
    global _runner
    if not config.metrics.enabled or _runner is not None:
        return
    runner = web.AppRunner(make_app(), access_log=None)
    await runner.setup()
    try:
        await web.TCPSite(runner, port=config.metrics.port).start()
    except OSError as e:
        await runner.cleanup()
        logger.error(f'Metrics are not served on the port {config.metrics.port}: {e.strerror}')
        return
    _runner = runner
    logger.info(f'Metrics: /metrics and /health on the port {config.metrics.port}')


async def stop() -> None:
    global _runner
    if _runner is not None:
        runner, _runner = _runner, None
        await runner.cleanup()
