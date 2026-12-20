"""Members are told the day of the draw when the owner schedules or moves it."""
from datetime import datetime, timedelta

import pytz

from app.core.scheduler.operations import TaskScheduler
from tests.factories import make_room, make_user

OWNER, U2, U3, U4 = 1001, 2002, 3003, 4004
ROOM = 790321
TYPED = "%Y-%m-%d %H:%M"
NOTICE_DAY = "%d.%m.%Y"


async def _room(session, members, owner_tz=None):
    await make_user(session, OWNER, language="eng", timezone=owner_tz)
    for uid, language, tz in members:
        await make_user(session, uid, language=language, timezone=tz)
    await make_room(session, owner_id=OWNER, number=ROOM, name="Family", budget="100",
                    members=tuple(uid for uid, _, _ in members))


async def _schedule(tg, when: datetime):
    await tg.click(OWNER, f"room_change-game-dt_{ROOM}")
    await tg.send(OWNER, when.strftime(TYPED))


def _texts(tg, uid):
    return [m.text for m in tg.messages(uid)]


async def test_members_are_told_the_day_in_their_language(tg, session):
    await _room(session, [(U2, "eng", None), (U3, "ru", None)])
    when = (datetime.now() + timedelta(days=10)).replace(hour=12, minute=34)

    await _schedule(tg, when)

    assert TaskScheduler().get_task(ROOM) is not None
    english, russian = _texts(tg, U2), _texts(tg, U3)
    assert len(english) == 1 and len(russian) == 1
    assert "The draw is scheduled" in english[0] and "Жеребьёвка назначена" in russian[0]
    for text in (english[0], russian[0]):
        assert "Family" in text and when.strftime(NOTICE_DAY) in text
        assert "12:34" not in text, "the time inside the range is a surprise"
    assert f"room_menu_{ROOM}" in tg.callback_data(U2)


async def test_owner_gets_only_the_confirmation(tg, session):
    await _room(session, [(U2, "eng", None), (U3, "eng", None)])
    await _schedule(tg, datetime.now() + timedelta(days=3))
    assert not any("The draw is scheduled!" in text for text in _texts(tg, OWNER))


async def test_the_day_is_shown_in_the_member_timezone(tg, session):
    """20:00 in UTC-11 is already the next day in UTC+14."""
    owner_tz, member_tz = pytz.timezone("Pacific/Pago_Pago"), pytz.timezone("Pacific/Kiritimati")
    await _room(session, [(U2, "eng", member_tz.zone), (U3, "eng", None)], owner_tz=owner_tz.zone)
    when = (datetime.now(owner_tz) + timedelta(days=5)).replace(hour=20, minute=0, tzinfo=None)

    await _schedule(tg, when)

    member_day = owner_tz.localize(when).astimezone(member_tz).date()
    assert member_day == when.date() + timedelta(days=1)
    assert member_day.strftime(NOTICE_DAY) in _texts(tg, U2)[-1]


async def test_moving_the_draw_to_another_day_is_announced(tg, session):
    await _room(session, [(U2, "eng", None), (U3, "eng", None)])
    await _schedule(tg, (datetime.now() + timedelta(days=3)).replace(hour=12, minute=0))
    later = (datetime.now() + timedelta(days=6)).replace(hour=12, minute=0)

    await _schedule(tg, later)

    texts = _texts(tg, U2)
    assert len(texts) == 2
    assert "The draw has been moved" in texts[1] and later.strftime(NOTICE_DAY) in texts[1]


async def test_another_time_on_the_same_day_is_not_announced(tg, session):
    await _room(session, [(U2, "eng", None), (U3, "eng", None)])
    day = datetime.now() + timedelta(days=4)
    await _schedule(tg, day.replace(hour=10, minute=0))

    await _schedule(tg, day.replace(hour=16, minute=0))

    assert len(_texts(tg, U2)) == 1


async def test_a_member_who_blocked_the_bot_does_not_stop_the_others(tg, session):
    await _room(session, [(U2, "eng", None), (U3, "eng", None), (U4, "eng", None)])
    tg.api.blocked.add(U3)

    await _schedule(tg, datetime.now() + timedelta(days=2))

    assert TaskScheduler().get_task(ROOM) is not None
    assert len(_texts(tg, U2)) == 1 and len(_texts(tg, U4)) == 1
    assert "The draw is scheduled for" in tg.last_text(OWNER)
