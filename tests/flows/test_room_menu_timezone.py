"""The scheduled draw date in the room menu is shown in the viewer's timezone."""
from datetime import datetime, time, timedelta

import pytz

from app.core.scheduler.operations import TaskScheduler
from tests.factories import make_room, make_user

OWNER, MEMBER, U3 = 1001, 2002, 3003
ROOM = 789015
OWNER_TZ = "Pacific/Kiritimati"  # UTC+14
MEMBER_TZ = "Pacific/Pago_Pago"  # UTC-11: 25 hours behind, always another date


async def test_room_menu_shows_draw_date_in_viewer_timezone(tg, session):
    await make_user(session, OWNER, language="eng", timezone=OWNER_TZ)
    await make_user(session, MEMBER, language="eng", timezone=MEMBER_TZ)
    await make_user(session, U3, language="eng")
    await make_room(session, owner_id=OWNER, number=ROOM, members=(MEMBER, U3))

    owner_tz = pytz.timezone(OWNER_TZ)
    draw_at = owner_tz.localize(datetime.combine(datetime.now(owner_tz).date() + timedelta(days=3), time(1, 0)))
    TaskScheduler().add_task(task_func=print, date_time=draw_at, task_id=ROOM)

    await tg.click(MEMBER, f"room_menu_{ROOM}")
    member_date = draw_at.astimezone(pytz.timezone(MEMBER_TZ)).strftime("%Y-%b-%d")
    assert member_date in tg.last_text(MEMBER)
    assert draw_at.strftime("%Y-%b-%d") not in tg.last_text(MEMBER)
