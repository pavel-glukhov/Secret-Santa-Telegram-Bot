"""The migrations on a real PostgreSQL (scripts/postgres_tests.py)."""
import asyncio
import os
import subprocess
import sys
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.database.models import Base
from tests.conftest import POSTGRES_URL

pytestmark = pytest.mark.skipif(not POSTGRES_URL, reason="needs PostgreSQL: scripts/postgres_tests.py")
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
async def empty_database():
    engine = create_async_engine(POSTGRES_URL, poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.exec_driver_sql("DROP SCHEMA public CASCADE")
        await conn.exec_driver_sql("CREATE SCHEMA public")
    yield engine
    await engine.dispose()


async def alembic(*args, fails=False):
    url = make_url(POSTGRES_URL)
    env = {**os.environ, "DATABASE_HOST": url.host, "DATABASE_PORT": str(url.port), "DATABASE_NAME": url.database,
           "DATABASE_USER": url.username, "DATABASE_PASSWORD": url.password}
    result = await asyncio.to_thread(subprocess.run, [sys.executable, "-m", "alembic", *args],
                                     cwd=ROOT, env=env, capture_output=True, text=True, check=False)
    assert bool(result.returncode) == fails, result.stderr[-3000:]
    return result.stderr


async def test_the_migrations_make_the_schema_of_the_models(empty_database):
    await alembic("upgrade", "head")
    async with empty_database.connect() as conn:
        diff = await conn.run_sync(lambda sync: compare_metadata(MigrationContext.configure(sync), Base.metadata))
    assert diff == [], "\n".join(map(str, diff))


async def test_the_migrations_go_down_and_up_again(empty_database):
    await alembic("upgrade", "head")
    await alembic("downgrade", "base")
    await alembic("upgrade", "head")


async def test_existing_contacts_are_kept_for_the_full_time(empty_database):
    """Nobody knows when the old addresses were entered: their days count from the upgrade."""
    await alembic("upgrade", "d5f7a9b1c3e4")
    async with empty_database.begin() as conn:
        await conn.execute(text("INSERT INTO users (user_id, encrypted_address, registered_at) "
                                "VALUES (1, 'x', now() - interval '2 years'), (2, NULL, now())"))
    await alembic("upgrade", "head")
    async with empty_database.connect() as conn:
        rows = (await conn.execute(text("SELECT user_id, contacts_updated_at > now() - interval '1 hour' "
                                        "FROM users ORDER BY user_id"))).all()
    assert [tuple(row) for row in rows] == [(1, True), (2, None)]


async def test_a_value_too_long_for_the_models_is_not_cut(empty_database):
    await alembic("upgrade", "e6a8b0c2d4f5")
    async with empty_database.begin() as conn:
        await conn.execute(text("INSERT INTO rooms (name, number, budget) VALUES (repeat('x', 30), 123456, '10')"))
    assert "rooms.name: 1 values longer than 16" in await alembic("upgrade", "head", fails=True)
    async with empty_database.connect() as conn:
        assert (await conn.execute(text("SELECT length(name) FROM rooms"))).scalar_one() == 30
