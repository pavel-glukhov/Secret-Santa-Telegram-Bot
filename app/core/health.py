"""
Health of a running bot.

Only one bot instance may work with a Redis database: two schedulers would
send every draw twice. The instance lock in Redis stops a second instance at
startup. The monitor keeps the lock and, while PostgreSQL and Redis answer,
touches the heartbeat file that the Docker healthcheck of polling mode reads.
"""
import asyncio
import logging
import os
import socket
import tempfile
from collections.abc import Awaitable, Callable
from pathlib import Path

from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.database.sessions import get_session
from app.core.redis import get_redis_client

logger = logging.getLogger(__name__)

HEARTBEAT_FILE = Path(tempfile.gettempdir()) / "santa-heartbeat"
# seconds between two checks; the healthcheck fails on a heartbeat older than HEARTBEAT_MAX_AGE
CHECK_INTERVAL = 20
HEARTBEAT_MAX_AGE = 60
CHECK_TIMEOUT = 5
SERVICES = ("postgres", "redis")

LOCK_KEY = "santa:instance"
# a lock not refreshed for this long (the instance was killed) is free again
LOCK_TTL = 60


async def service_problems(timeout: float = CHECK_TIMEOUT) -> dict[str, str]:
    """{service: error} of PostgreSQL and Redis that do not answer within the timeout. Does not raise."""
    answers = await asyncio.gather(_problem(_ping_database(), timeout), _problem(_ping_redis(), timeout))
    return {name: problem for name, problem in zip(SERVICES, answers) if problem}


async def _problem(ping: Awaitable, timeout: float) -> str | None:
    try:
        await asyncio.wait_for(ping, timeout)
    except TimeoutError:
        return f"no answer within {timeout:.0f} s"
    except (RedisError, SQLAlchemyError, OSError) as e:
        logger.debug("Health check failed", exc_info=e)
        # not the text: it may name the address and the user of the database
        return type(e.__cause__ or e).__name__
    return None


async def _ping_database() -> None:
    async with get_session() as session:
        await session.execute(text("SELECT 1"))


async def _ping_redis() -> None:
    await asyncio.to_thread(lambda: get_redis_client().ping())


async def health_report() -> tuple[bool, dict]:
    """(healthy, the answer of /health): the state of every service and of the instance lock."""
    problems = await service_problems()
    checks = {name: problems.get(name, "ok") for name in SERVICES}
    checks["instance_lock"] = "ok" if instance_lock.held else "not held"
    healthy = all(state == "ok" for state in checks.values())
    return healthy, {"status": "ok" if healthy else "unavailable", "checks": checks}


class InstanceLock:
    """
    A key in Redis naming the instance that runs the bot. The owner is the
    host name and process id: a container restarted after a crash has the
    same ones and takes its lock back at once.
    """

    def __init__(self, key: str = LOCK_KEY, ttl: int = LOCK_TTL, owner: str | None = None,
                 client: Callable[[], Redis] = lambda: get_redis_client()):
        self.key = key
        self.ttl = ttl
        self.owner = owner or f"{socket.gethostname()}:{os.getpid()}"
        self._client = client
        self.held = False

    def _take(self) -> str | None:
        """Take the lock or extend ours; returns the owner holding it now."""
        redis = self._client()
        if redis.set(self.key, self.owner, nx=True, ex=self.ttl):
            return self.owner
        holder = redis.get(self.key)
        if holder == self.owner:
            redis.expire(self.key, self.ttl)
        return holder

    async def acquire(self, wait: float = LOCK_TTL, poll: float = 2) -> str | None:
        """
        Take the lock, waiting up to `wait` seconds for a killed instance's
        lock to expire. Returns None when taken, else the owner holding it.
        """
        loop = asyncio.get_running_loop()
        deadline = loop.time() + wait
        waiting = False
        while True:
            holder = await asyncio.to_thread(self._take)
            if holder == self.owner:
                self.held = True
                return None
            if loop.time() >= deadline:
                return holder
            if not waiting:
                logger.warning(f"The instance lock is held by {holder}, waiting up to {wait:.0f} s for it")
                waiting = True
            await asyncio.sleep(poll)

    async def refresh(self) -> bool:
        """Extend the lock; False when another instance holds it. Raises RedisError."""
        holder = await asyncio.to_thread(self._take)
        self.held = holder == self.owner
        if not self.held:
            logger.critical(f"The instance lock is held by {holder}: "
                            f"another bot instance works with this Redis database")
        return self.held

    def release(self) -> None:
        """Free the lock if this instance holds it."""
        if not self.held:
            return
        self.held = False
        try:
            redis = self._client()
            if redis.get(self.key) == self.owner:
                redis.delete(self.key)
        except RedisError as e:
            logger.warning(f"The instance lock was not freed, it expires in {self.ttl} seconds: {e}")


class Monitor:
    """Every `interval` seconds: refresh the lock, check the services, touch the heartbeat."""

    def __init__(self, lock: InstanceLock, heartbeat: Path = HEARTBEAT_FILE,
                 interval: float = CHECK_INTERVAL):
        self.lock = lock
        self.heartbeat = heartbeat
        self.interval = interval
        self.healthy = True
        # the scheduler asks before it goes to Redis
        self.redis_answers = True
        self._task: asyncio.Task | None = None

    async def check(self) -> bool:
        problems = await service_problems()
        self.redis_answers = "redis" not in problems
        if not problems:
            try:
                if not await asyncio.wait_for(self.lock.refresh(), CHECK_TIMEOUT):
                    problems["instance_lock"] = "held by another instance"
            except (TimeoutError, RedisError, OSError) as e:
                problems["instance_lock"] = f"not refreshed, {type(e).__name__}"
        healthy = not problems
        if healthy != self.healthy:
            if healthy:
                logger.info("Health check passes again")
            else:
                logger.error("Health check failed: "
                             + ", ".join(f"{name}: {problem}" for name, problem in problems.items()))
        self.healthy = healthy
        return healthy

    async def beat(self) -> bool:
        healthy = await self.check()
        if healthy:
            self.heartbeat.touch()
        return healthy

    async def _run(self) -> None:
        while True:
            await self.beat()
            await asyncio.sleep(self.interval)

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name="health-monitor")

    def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            self._task = None
        self.redis_answers = True
        self.heartbeat.unlink(missing_ok=True)


instance_lock = InstanceLock()
monitor = Monitor(instance_lock)
