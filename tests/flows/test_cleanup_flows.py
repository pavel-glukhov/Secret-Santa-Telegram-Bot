"""Room number choice without loading all rooms; the draw time shown when set."""
from datetime import datetime, timedelta

from sqlalchemy import event

from app.core.database.repo.rooms import RoomRepo
from tests.factories import make_room, make_user

OWNER, U2, U3 = 1001, 2002, 3003
ROOM = 789777


async def test_new_room_number_does_not_load_all_rooms(session):
    await make_user(session, 1)
    for number in (100001, 100002, 100003):
        await make_room(session, owner_id=1, number=number)
    statements = []
    engine = session.bind.sync_engine
    listener = lambda conn, cursor, statement, *args: statements.append(statement)  # noqa: E731
    event.listen(engine, "before_cursor_execute", listener)
    try:
        room = await RoomRepo(session).create(name="A", owner_id=1, budget="1", user_wish="w")
    finally:
        event.remove(engine, "before_cursor_execute", listener)
    assert room.number not in (100001, 100002, 100003)
    unfiltered = [s for s in statements if "FROM rooms" in s and "WHERE" not in s]
    assert unfiltered == [], unfiltered


async def test_confirmation_shows_the_time_the_game_menu_shows(tg, session):
    for uid in (OWNER, U2, U3):
        await make_user(session, uid, language="eng")
    await make_room(session, owner_id=OWNER, number=ROOM, members=(U2, U3))
    when = (datetime.now() + timedelta(days=2)).replace(hour=10, minute=0)

    await tg.click(OWNER, f"room_change-game-dt_{ROOM}")
    await tg.send(OWNER, when.strftime("%Y-%m-%d %H:%M"))
    confirmation = tg.last_text(OWNER)
    await tg.click(OWNER, f"room_start-game_{ROOM}")

    shown = when.strftime("%b-%d-%Y 10:00")
    assert shown in confirmation and shown in tg.last_text(OWNER)
