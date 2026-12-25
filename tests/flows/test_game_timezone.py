"""Scheduled draw time is shown in the owner's timezone."""
from datetime import datetime, timedelta

import pytz

from tests.factories import make_room, make_user

OWNER, U2, U3 = 1001, 2002, 3003
ROOM = 789013
TZ = "Pacific/Kiritimati"  # UTC+14: differs from any server timezone


async def test_game_menu_shows_draw_time_in_owner_timezone(tg, session):
    await make_user(session, OWNER, language="eng", timezone=TZ)
    for uid in (U2, U3):
        await make_user(session, uid, language="eng")
    await make_room(session, owner_id=OWNER, number=ROOM, members=(U2, U3))

    local = (datetime.now(pytz.timezone(TZ)) + timedelta(days=2)).replace(hour=10, minute=0)
    await tg.click(OWNER, f"room_change-game-dt_{ROOM}")
    await tg.send(OWNER, local.strftime("%Y-%m-%d %H:%M"))
    await tg.click(OWNER, f"room_start-game_{ROOM}")

    assert local.strftime("%d.%m.%Y 10:00") in tg.last_text(OWNER)
