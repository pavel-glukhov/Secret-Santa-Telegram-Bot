"""The admin panel: the log, the charts, the deletion of old addresses and phones."""
from datetime import datetime, timedelta, timezone

import pytest

from app.bot.communication.contacts_cleanup import delete_old_contacts
from app.core.database.models import GameResult
from app.core.database.repo.admin_log import AdminLogRepo
from app.services.room_pin import set_pin
from tests.factories import get_room, get_user, make_room, make_user
from tests.web.test_admin_manage import post
from tests.web.test_admin_panel import ADMIN, U1, admin_chat, auth, client  # noqa: F401

DATA = {"encrypted_address": b"address", "encrypted_number": b"phone"}
ROOM = 791500


def ago(days):
    return datetime.now(timezone.utc) - timedelta(days=days)


@pytest.fixture
async def admin(session):
    await make_user(session, ADMIN, language="ru", first_name="Dan")


async def player(session, user_id, entered=100, **fields):
    return await make_user(session, user_id, language="eng", registered_at=ago(400),
                           contacts_updated_at=ago(entered), **{**DATA, **fields})


async def has_contacts(session, user_id):
    user = await get_user(session, user_id)
    assert bool(user.encrypted_address) == bool(user.encrypted_number)
    return bool(user.encrypted_address)


async def set_days(client, days):  # noqa: F811
    return await post(client, "settings/contacts", {"days": days})


async def test_nothing_is_deleted_until_an_administrator_sets_the_days(client, tg, admin, session):  # noqa: F811
    await player(session, U1, entered=2000)
    assert (await client.get("/admin/api/settings", headers=auth())).json()["contacts_days"] == 0
    assert await delete_old_contacts() == 0
    await set_days(client, 30)
    await set_days(client, 0)
    assert await delete_old_contacts() == 0 and await has_contacts(session, U1)


async def test_only_contacts_nobody_needs_are_deleted(client, tg, admin, session):  # noqa: F811
    finished, playing, recent, gift_day, fresh, no_room = range(3001, 3007)
    for user_id in (finished, playing, recent, gift_day, no_room):
        await player(session, user_id)
    await player(session, fresh, entered=1)
    closed = {"is_closed": True, "closed_at": ago(60)}
    await make_room(session, owner_id=finished, number=ROOM, members=(playing, recent, gift_day, fresh), **closed)
    await make_room(session, owner_id=playing, number=ROOM + 1)
    await make_room(session, owner_id=recent, number=ROOM + 2, is_closed=True, closed_at=ago(5))
    await make_room(session, owner_id=gift_day, number=ROOM + 3, exchange_date=ago(3).date(), **closed)
    await set_days(client, 30)
    affected = (await client.get("/admin/api/settings/contacts", params={"days": 30}, headers=auth())).json()
    assert affected == {"users": 2}

    assert await delete_old_contacts() == 2

    kept = {user_id for user_id in range(3001, 3007) if await has_contacts(session, user_id)}
    assert kept == {playing, recent, gift_day, fresh}
    assert "have been deleted" in tg.last_text(finished)
    assert tg.messages(playing) == []
    assert (await get_user(session, finished)).first_name, "only the address and the phone"
    entry = (await AdminLogRepo(session).list())[0]
    assert entry["action"] == "contacts_deleted" and entry["admin"] is None and entry["details"] == "2"
    assert await delete_old_contacts() == 0, "once"


async def test_a_new_address_starts_the_days_again(tg, session):
    await player(session, U1, entered=500)
    await tg.click(U1, "profile_edit_address")
    await tg.send(U1, "Almaty, Abay 10")
    entered = (await get_user(session, U1)).contacts_updated_at
    assert (entered if entered.tzinfo else entered.replace(tzinfo=timezone.utc)) > ago(1)


async def test_the_days_are_checked(client, admin):  # noqa: F811
    for days in (-1, 3651, "soon"):
        assert (await set_days(client, days)).status_code == 422
    assert (await post(client, "settings/contacts", {"days": 5}, user=U1)).status_code == 403
    for path in ("log", "charts", "settings", "settings/contacts?days=1"):
        assert (await client.get(f"/admin/api/{path}")).status_code == 401, path


async def test_the_actions_are_in_the_log(client, tg, admin, session):  # noqa: F811
    await player(session, U1)
    await make_room(session, owner_id=U1, number=ROOM)
    await post(client, f"rooms/{ROOM}/close")
    await post(client, f"rooms/{ROOM}/close")
    await post(client, f"users/{U1}/ban", {"banned": True})
    await set_days(client, 45)

    log = (await client.get("/admin/api/log", headers=auth())).json()

    assert [(e["action"], e["target"], e["details"]) for e in log] == [
        ("contacts_days", None, "45"), ("ban", str(U1), None), ("room_close", str(ROOM), None)]
    assert log[0]["admin"]["user_id"] == ADMIN and log[0]["admin"]["name"] == "Dan"


async def test_the_charts_count_every_day(client, admin, session):  # noqa: F811
    await player(session, U1)
    room = await make_room(session, owner_id=U1, number=ROOM, created_at=ago(3))
    session.add_all(GameResult(room_id=room.id, sender_id=U1, recipient_id=U1, assigned_at=ago(2)) for _ in range(3))
    await session.commit()

    days = (await client.get("/admin/api/charts", params={"days": 7}, headers=auth())).json()

    assert len(days) == 7 and days[-1]["date"] == datetime.now().date().isoformat()
    assert sum(d["users"] for d in days) == 1 and days[-1]["users"] == 1, "U1 came 400 days ago"
    assert [d["rooms"] for d in days] == [0, 0, 0, 1, 0, 0, 0]
    assert [d["draws"] for d in days] == [0, 0, 0, 0, 1, 0, 0], "a draw is one, whatever the players"


async def test_the_pin_and_the_limit_of_attempts(client, tg, admin, session):  # noqa: F811
    async def stored():
        answer = (await client.get("/admin/api/settings", headers=auth())).json()
        return {name: answer[name] for name in ("pin_enabled", "join_attempts", "join_pause")}

    assert await stored() == {"pin_enabled": False, "join_attempts": 5, "join_pause": 60}
    for wrong in ({"attempts": 2}, {"attempts": 101}, {"pause": 0}, {"pause": 10081}, {"pin_enabled": None}):
        body = {"pin_enabled": True, "attempts": 5, "pause": 60, **wrong}
        assert (await post(client, "settings/join", body)).status_code == 422, wrong
    body = {"pin_enabled": True, "attempts": 10, "pause": 30}
    assert (await post(client, "settings/join", body, user=U1)).status_code == 403
    assert (await post(client, "settings/join", body)).status_code == 200
    assert await stored() == {"pin_enabled": True, "join_attempts": 10, "join_pause": 30}
    entry = (await AdminLogRepo(session).list())[0]
    assert entry["action"] == "join_settings" and entry["details"] == "PIN on · 10 · 30 min"


async def test_the_panel_shows_that_a_room_has_a_pin_but_not_the_pin(client, tg, admin, session):  # noqa: F811
    await player(session, U1)
    await make_room(session, owner_id=U1, number=ROOM)
    await set_pin(session, ROOM, "31415926")
    answer = await client.get(f"/admin/api/rooms/{ROOM}", headers=auth())
    assert answer.json()["pin"] is True
    key = (await get_room(session, ROOM)).join_key
    assert "31415926" not in answer.text and key not in answer.text
