"""Room jobs removed together; what a member still has to fill in."""
from datetime import datetime, timedelta, timezone

from app.bot.readiness import ADDRESS, WISH, missing_details
from app.core.config.app_config import load_config
from app.core.encryption import CryptData
from app.core.database.models import User
from app.core.scheduler.operations import EXCHANGE, REMINDER, TaskScheduler, room_task_id

ROOM, OTHER_ROOM = 790555, 790556


def job():
    """A job function the RedisJobStore can store by reference."""


async def test_room_tasks_are_removed_together(running_scheduler):
    later = datetime.now(timezone.utc) + timedelta(days=3)
    ids = [room_task_id(ROOM), room_task_id(ROOM, REMINDER), room_task_id(ROOM, EXCHANGE), room_task_id(OTHER_ROOM)]
    for task_id in ids:
        TaskScheduler().add_task(job, later, task_id)

    TaskScheduler().remove_room_tasks(ROOM)

    assert [j.id for j in TaskScheduler().get_all_tasks()] == [str(OTHER_ROOM)]


def test_draw_job_id_is_the_room_number():
    assert room_task_id(ROOM) == str(ROOM)
    assert room_task_id(ROOM, REMINDER) == f"{ROOM}-reminder"


def test_missing_details_for_sent_gifts():
    user = User(user_id=1, encrypted_address=None, encrypted_number=CryptData(load_config().encryption.key).encrypt("x"))
    assert missing_details(user, wish=None) == [WISH, ADDRESS]
    encrypt = CryptData(load_config().encryption.key).encrypt
    ready = User(user_id=2, encrypted_address=encrypt("a"), encrypted_number=encrypt("n"))
    assert missing_details(ready, wish="socks") == []


def test_address_and_phone_are_not_needed_when_gifts_are_handed_over():
    user = User(user_id=1, encrypted_address=None, encrypted_number=None)
    assert missing_details(user, wish="socks", gifts_are_sent=False) == []
    assert missing_details(user, wish="", gifts_are_sent=False) == [WISH]
