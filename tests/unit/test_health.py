"""
One bot instance per Redis database, the heartbeat for the Docker
healthcheck and the /health endpoint of webhook mode.
"""
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisConnectionError

import app.core.health as health
import app.web.routers.health as health_route
from app.core.health import HEARTBEAT_FILE, HEARTBEAT_MAX_AGE, InstanceLock, Monitor
from app.core.redis import get_redis_client

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def lock(redis_server):
    return InstanceLock(owner="host-a:1")


@pytest.fixture
def other(redis_server):
    return InstanceLock(owner="host-b:1")


async def test_second_instance_gets_the_owner_of_the_lock(lock, other):
    assert await lock.acquire(wait=0) is None
    assert await other.acquire(wait=0) == "host-a:1"
    assert lock.held and not other.held


async def test_lock_is_free_after_release(lock, other):
    await lock.acquire(wait=0)
    lock.release()
    assert await other.acquire(wait=0) is None


async def test_restarted_instance_takes_its_lock_back(lock):
    await lock.acquire(wait=0)
    restarted = InstanceLock(owner="host-a:1")
    assert await restarted.acquire(wait=0) is None


async def test_lock_of_a_killed_instance_expires(redis_server):
    killed = InstanceLock(owner="host-a:1", ttl=1)
    await killed.acquire(wait=0)
    started = time.monotonic()
    assert await InstanceLock(owner="host-b:1").acquire(wait=5, poll=0.1) is None
    assert time.monotonic() - started < 3


async def test_refresh_keeps_the_lock_alive(redis_server):
    lock = InstanceLock(owner="host-a:1", ttl=60)
    await lock.acquire(wait=0)
    get_redis_client().expire(lock.key, 5)
    assert await lock.refresh() is True
    assert get_redis_client().ttl(lock.key) > 50


async def test_refresh_reports_a_lock_taken_by_another_instance(lock, other):
    await lock.acquire(wait=0)
    get_redis_client().set(lock.key, other.owner)
    assert await lock.refresh() is False
    assert not lock.held


async def test_release_does_not_free_the_lock_of_another_instance(lock, other):
    await lock.acquire(wait=0)
    get_redis_client().set(lock.key, other.owner)
    lock.release()
    assert get_redis_client().get(lock.key) == other.owner


def _refused(*args):
    raise RedisConnectionError("Connection refused")


def test_release_without_redis_does_not_raise():
    lock = InstanceLock(owner="host-a:1", client=lambda: SimpleNamespace(get=_refused))
    lock.held = True
    lock.release()
    assert not lock.held


@pytest.fixture
def heartbeat(tmp_path):
    return tmp_path / "heartbeat"


async def test_heartbeat_is_touched_while_services_answer(lock, heartbeat, monkeypatch):
    monkeypatch.setattr(health, "service_problems", AsyncMock(return_value={}))
    await lock.acquire(wait=0)
    assert await Monitor(lock, heartbeat).beat() is True
    assert heartbeat.exists()


async def test_no_heartbeat_when_a_service_is_down(lock, heartbeat, monkeypatch):
    monkeypatch.setattr(health, "service_problems", AsyncMock(return_value={"postgres": "OSError"}))
    await lock.acquire(wait=0)
    assert await Monitor(lock, heartbeat).beat() is False
    assert not heartbeat.exists()


async def test_the_scheduler_is_told_when_redis_is_down_and_back(lock, heartbeat, monkeypatch):
    problems = AsyncMock(return_value={"redis": "ConnectionError"})
    monkeypatch.setattr(health, "service_problems", problems)
    await lock.acquire(wait=0)
    monitor = Monitor(lock, heartbeat)
    await monitor.check()
    assert not monitor.redis_answers
    # PostgreSQL is not a reason to stop the scheduler
    problems.return_value = {"postgres": "OSError"}
    await monitor.check()
    assert monitor.redis_answers


async def test_no_heartbeat_when_another_instance_took_the_lock(lock, other, heartbeat, monkeypatch):
    monkeypatch.setattr(health, "service_problems", AsyncMock(return_value={}))
    await lock.acquire(wait=0)
    get_redis_client().set(lock.key, other.owner)
    assert await Monitor(lock, heartbeat).beat() is False
    assert not heartbeat.exists()


async def test_monitor_touches_the_heartbeat_until_stopped(lock, heartbeat, monkeypatch):
    monkeypatch.setattr(health, "service_problems", AsyncMock(return_value={}))
    await lock.acquire(wait=0)
    monitor = Monitor(lock, heartbeat, interval=0.01)
    monitor.start()
    for _ in range(100):
        if heartbeat.exists():
            break
        await health.asyncio.sleep(0.01)
    assert heartbeat.exists()
    monitor.stop()
    assert not heartbeat.exists()


async def test_no_problems_with_database_and_redis(db_engine, redis_server):
    assert await health.service_problems() == {}


async def test_services_not_ok_without_redis(db_engine, redis_server, monkeypatch):
    monkeypatch.setattr(health, "get_redis_client", lambda: SimpleNamespace(ping=_refused))
    assert await health.service_problems() == {"redis": "ConnectionError"}


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(health_route.router)
    with TestClient(app) as c:
        yield c


@pytest.mark.parametrize("held, services, status", [
    (True, True, 200), (True, False, 503), (False, True, 503)])
def test_health_endpoint(client, monkeypatch, held, services, status):
    monkeypatch.setattr(health.instance_lock, "held", held)
    monkeypatch.setattr(health, "service_problems",
                        AsyncMock(return_value={} if services else {"postgres": "OSError"}))
    answer = client.get("/health")
    assert answer.status_code == status
    assert answer.json() == {
        "status": "ok" if status == 200 else "unavailable",
        "checks": {"postgres": "ok" if services else "OSError", "redis": "ok",
                   "instance_lock": "ok" if held else "not held"}}


def _backend_healthcheck(compose_file):
    compose = yaml.safe_load((ROOT / compose_file).read_text(encoding="utf-8"))
    return " ".join(compose["services"]["backend"]["healthcheck"]["test"])


def test_polling_healthcheck_reads_the_heartbeat_file():
    test = _backend_healthcheck("docker-compose_long_polling.yaml")
    assert f"/tmp/{HEARTBEAT_FILE.name}" in test and f"> {HEARTBEAT_MAX_AGE}" in test
    assert health.CHECK_INTERVAL * 2 <= HEARTBEAT_MAX_AGE


def test_webhook_healthcheck_asks_the_health_endpoint():
    assert "localhost:8000/health" in _backend_healthcheck("docker-compose.yaml")


def test_health_endpoint_is_not_public():
    caddyfile = (ROOT / "deploy/caddy/Caddyfile").read_text(encoding="utf-8")
    assert "respond /health 404" in caddyfile
