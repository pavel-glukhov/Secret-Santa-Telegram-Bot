"""
The scheduler keeps in Redis the import path of a job's function: a renamed or
moved function loses every draw scheduled before the upgrade.
"""
from datetime import UTC, datetime

import pytest
from apscheduler.jobstores.redis import RedisJobStore
from apscheduler.util import obj_to_ref, ref_to_obj
from redis.exceptions import ConnectionError as RedisConnectionError

from app.bot.communication.contacts_cleanup import delete_old_contacts
from app.bot.communication.draw_recovery import recover_draws
from app.bot.communication.draw_reminder import send_draw_reminder
from app.bot.communication.exchange_reminder import send_exchange_followup, send_exchange_reminder
from app.bot.communication.group_cards import refresh_cards
from app.bot.communication.result_mailing import send_result_of_game
from app.core.config.app_config import load_config
from app.core.health import monitor
from app.core.redis import create_async_redis, create_redis_pool
from app.core.scheduler import create_job_stores

# do not change a path here: keep the old name importable instead
STORED = {
    "app.bot.communication.result_mailing:send_result_of_game": send_result_of_game,
    "app.bot.communication.draw_reminder:send_draw_reminder": send_draw_reminder,
    "app.bot.communication.exchange_reminder:send_exchange_reminder": send_exchange_reminder,
    "app.bot.communication.exchange_reminder:send_exchange_followup": send_exchange_followup,
    "app.bot.communication.draw_recovery:recover_draws": recover_draws,
    "app.bot.communication.group_cards:refresh_cards": refresh_cards,
    "app.bot.communication.contacts_cleanup:delete_old_contacts": delete_old_contacts,
}


@pytest.mark.parametrize("path", STORED)
def test_a_stored_job_finds_its_function(path):
    assert ref_to_obj(path) is STORED[path]
    assert obj_to_ref(STORED[path]) == path


def test_the_scheduler_does_not_wait_for_a_redis_that_is_down(monkeypatch):
    # get_due_jobs runs in the event loop: every second it waits, the whole bot stands still
    asked = []
    monkeypatch.setattr(RedisJobStore, "get_due_jobs", lambda self, now: asked.append(now) or [])
    store = create_job_stores(load_config())["default"]
    now = datetime.now(UTC)
    assert store.get_due_jobs(now) == []
    monkeypatch.setattr(monitor, "redis_answers", False)
    with pytest.raises(RedisConnectionError):
        store.get_due_jobs(now)
    assert asked == [now]


def test_no_client_repeats_a_failed_connection_for_long():
    config = load_config()
    clients = {
        "scheduler": create_job_stores(config)["default"].redis.connection_pool,
        "bot": create_redis_pool(config),
        "states": create_async_redis(config).connection_pool,
    }
    for name, pool in clients.items():
        kwargs = pool.connection_kwargs
        assert kwargs["retry"]._retries == 1, name
        assert kwargs["socket_connect_timeout"] == kwargs["socket_timeout"] == 5, name
