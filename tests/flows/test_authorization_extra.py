"""Access checks inside FSM flows and validation of values taken from callback data."""
from sqlalchemy import update

from app.core.database.models import Room
from tests.factories import get_room, get_user, make_room, make_user

OWNER = 1001
MEMBER = 2002
ROOM = 567891


async def _setup(session):
    await make_user(session, OWNER, language="eng", username="owner")
    await make_user(session, MEMBER, language="eng", username="member")
    await make_room(session, owner_id=OWNER, number=ROOM, name="Family", members=(MEMBER,))


async def test_ownership_lost_in_the_middle_of_a_flow(tg, session):
    """Owner opens 'rename', ownership is transferred meanwhile, then the old owner sends the name."""
    await _setup(session)
    await tg.click(OWNER, f"room_change-name_{ROOM}")
    await session.execute(update(Room).where(Room.number == ROOM).values(owner_id=MEMBER))
    await session.commit()

    await tg.send(OWNER, "Hacked")
    assert (await get_room(session, ROOM)).name == "Family"


async def test_forged_timezone_is_not_saved(tg, session):
    await _setup(session)
    await tg.click(OWNER, "change_time_zone")
    await tg.click(OWNER, "selected_letter:K")
    await tg.click(OWNER, "selected_country:KZ")
    await tg.click(OWNER, "selected_timezone:Not/AZone")
    assert (await get_user(session, OWNER)).timezone is None
