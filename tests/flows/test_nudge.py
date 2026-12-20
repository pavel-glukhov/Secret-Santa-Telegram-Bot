"""The owner reminds the players who are not ready, at most once in NUDGE_COOLDOWN."""
from app.bot.handlers.rooms.members import NUDGE_COOLDOWN, NUDGE_KEY
from app.core.config.app_config import load_config
from app.core.database.models import DELIVERY_IN_PERSON
from app.core.encryption import CryptData
from app.core.redis import get_redis_client
from tests.factories import make_room, make_user

OWNER, B, C = 1001, 2002, 3003
ROOM = 790999


async def _room(session, wishes=None, ready=(), **room_fields):
    crypt = CryptData(load_config().encryption.key)
    for uid, name in ((OWNER, "Olga"), (B, "Boris"), (C, "Chloe")):
        contacts = dict(encrypted_address=crypt.encrypt("Abay 1"), encrypted_number=crypt.encrypt("+77001112233")) \
            if uid in ready else {}
        await make_user(session, uid, language="eng", first_name=name, last_name=None, username=None, **contacts)
    await make_room(session, owner_id=OWNER, number=ROOM, name="Family", members=(B, C),
                    wishes=wishes or {}, **room_fields)


async def test_owner_can_remind_those_not_ready(tg, session):
    await _room(session)
    await tg.click(OWNER, f"room_member-list_{ROOM}")
    assert f"room_nudge_{ROOM}" in tg.callback_data(OWNER)


async def test_no_reminder_button_when_everyone_is_ready(tg, session):
    # the owner is not ready, but does not remind themselves
    await _room(session, delivery_mode=DELIVERY_IN_PERSON, wishes={B: "Tea", C: "Book"})
    await tg.click(OWNER, f"room_member-list_{ROOM}")
    assert f"room_nudge_{ROOM}" not in tg.callback_data(OWNER)


async def test_only_players_not_ready_are_reminded(tg, session):
    await _room(session, wishes={B: "Tea", C: "Book"}, ready=(B,))
    await tg.click(OWNER, f"room_member-list_{ROOM}")
    await tg.click(OWNER, f"room_nudge_{ROOM}")

    reminder = tg.last_text(C)
    assert "A reminder from the owner of room Family" in reminder
    assert "delivery address" in reminder and "wishes" not in reminder.split("missing:")[1]
    assert f"menu_user_profile" in tg.callback_data(C)
    assert tg.messages(B) == []
    report = tg.last_text(OWNER)
    assert "Reminder sent" in report and "Chloe" in report and "Boris" not in report
    assert 0 < get_redis_client().ttl(NUDGE_KEY.format(room=ROOM)) <= NUDGE_COOLDOWN


async def test_reminders_are_not_repeated_within_the_cooldown(tg, session):
    await _room(session)
    await tg.click(OWNER, f"room_member-list_{ROOM}")
    await tg.click(OWNER, f"room_nudge_{ROOM}")
    received = len(tg.messages(B))

    await tg.click(OWNER, f"room_member-list_{ROOM}")
    await tg.click(OWNER, f"room_nudge_{ROOM}")

    assert len(tg.messages(B)) == received
    assert "6 h" in tg.last_text(OWNER)


async def test_a_member_cannot_remind(tg, session):
    await _room(session)
    await tg.click(B, f"room_nudge_{ROOM}")
    assert tg.messages(C) == []


async def test_no_reminders_after_the_draw(tg, session):
    await _room(session, is_closed=True)
    await tg.click(OWNER, f"room_nudge_{ROOM}")
    assert tg.messages(B) == [] and tg.messages(C) == []
