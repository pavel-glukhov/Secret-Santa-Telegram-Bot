"""The admin panel: one room, one user, their actions, the donations, and what a block means in the bot."""
import json
from datetime import date, datetime, timedelta, timezone

import pytest

from app.bot.communication.result_mailing import send_result_of_game
from app.core.database.models import Donation, GameResult
from app.core.database.repo.admin_search import AdminSearchRepo
from app.core.database.repo.stats import StatsRepo
from app.core.scheduler.operations import TaskScheduler
from tests.factories import game_results, get_room, get_user, make_room, make_user
from tests.web.test_admin_panel import ADMIN, ROOM, SUPER, U1, U2, admin_chat, auth, client, users  # noqa: F401

U3 = 2003


@pytest.fixture
async def room(users, session):  # noqa: F811
    """An open room of U1 with four players, three of them reachable apart from the owner."""
    await make_user(session, U3, language="eng", first_name="Cara")
    return await make_room(session, owner_id=U1, number=ROOM, name="Office", members=(U3, SUPER, ADMIN),
                           wishes={U1: "a secret wish"})


async def post(client, path, body=None, user=ADMIN):  # noqa: F811
    return await client.post(f"/admin/api/{path}", json=body or {}, headers=auth(user))


def in_days(days):
    return datetime.now(timezone.utc) + timedelta(days=days)


async def test_the_new_api_is_for_the_administrators_only(client, room):  # noqa: F811
    paths = [f"rooms/{ROOM}/draw/cancel", f"rooms/{ROOM}/close", f"rooms/{ROOM}/reopen", "donations/1/refund"]
    for path in paths:
        assert (await post(client, path, user=U1)).status_code == 403, path
        assert (await client.post(f"/admin/api/{path}")).status_code == 401, path
    assert (await post(client, f"rooms/{ROOM}/draw", {"draw_at": in_days(1).isoformat()}, U1)).status_code == 403
    assert (await post(client, f"users/{U3}/ban", {"banned": True}, U1)).status_code == 403
    for path in (f"rooms/{ROOM}", f"users/{U1}", "donations"):
        assert (await client.get(f"/admin/api/{path}", headers=auth(U1))).status_code == 403, path


async def test_a_room_says_who_is_not_ready_without_the_details(client, room):  # noqa: F811
    data = (await client.get(f"/admin/api/rooms/{ROOM}", headers=auth())).json()

    people = {p["user_id"]: p for p in data["people"]}
    assert set(people) == {U1, U3, SUPER, ADMIN} and people[U1]["owner"] is True
    assert people[U1]["missing"] == [] and people[U3]["missing"] == ["wish", "address", "number"]
    assert "secret" not in json.dumps(data)


async def test_what_does_not_exist_is_not_found(client, users):  # noqa: F811
    for path in ("rooms/999999", "users/999999"):
        assert (await client.get(f"/admin/api/{path}", headers=auth())).status_code == 404
    assert (await client.get("/admin/api/rooms/5000000000", headers=auth())).status_code == 422
    assert (await post(client, "users/999999/ban", {"banned": True})).status_code == 404


async def test_the_draw_is_set_moved_and_cancelled(client, tg, room, session):  # noqa: F811
    first, second = in_days(3), in_days(5)
    assert (await post(client, f"rooms/{ROOM}/draw", {"draw_at": first.isoformat()})).status_code == 200
    assert abs(TaskScheduler().get_task(ROOM).next_run_time - first) < timedelta(seconds=1)
    assert "administrator set the draw" in tg.last_text(U1), "the owner is told"
    assert "Office" in tg.last_text(U3), "and the members"

    assert (await post(client, f"rooms/{ROOM}/draw", {"draw_at": second.isoformat()})).status_code == 200
    assert abs(TaskScheduler().get_task(ROOM).next_run_time - second) < timedelta(seconds=1)
    reminder = TaskScheduler().get_task(f"{ROOM}-reminder")
    assert abs(reminder.next_run_time - (second - timedelta(days=1))) < timedelta(seconds=1)

    assert (await post(client, f"rooms/{ROOM}/draw/cancel")).status_code == 200
    assert TaskScheduler().get_all_tasks() == []
    assert (await get_room(session, ROOM)).draw_at is None, "a cancelled draw is not restored"
    assert "cancelled the draw" in tg.last_text(U1) and "cancelled the draw" in tg.last_text(U3)
    again = await post(client, f"rooms/{ROOM}/draw/cancel")
    assert again.status_code == 409 and again.json()["detail"] == "no_draw"


async def test_a_gift_day_before_the_new_draw_is_reset(client, tg, room, session):  # noqa: F811
    room.exchange_date = date.today() + timedelta(days=4)
    await session.commit()
    await post(client, f"rooms/{ROOM}/draw", {"draw_at": in_days(10).isoformat()})
    assert (await get_room(session, ROOM)).exchange_date is None


async def test_a_draw_that_cannot_be_is_refused(client, tg, room, session):  # noqa: F811
    past = await post(client, f"rooms/{ROOM}/draw", {"draw_at": in_days(-1).isoformat()})
    assert past.status_code == 422 and past.json()["detail"] == "past"
    naive = await post(client, f"rooms/{ROOM}/draw", {"draw_at": "2030-01-01T10:00:00"})
    assert naive.status_code == 422, "a time without a timezone is ambiguous"
    await make_room(session, owner_id=U1, number=ROOM + 1, members=(U3,))
    few = await post(client, f"rooms/{ROOM + 1}/draw", {"draw_at": in_days(1).isoformat()})
    assert few.status_code == 409 and few.json()["detail"] == "few_players"


async def test_a_room_is_closed_and_reopened(client, tg, room, session):  # noqa: F811
    await post(client, f"rooms/{ROOM}/draw", {"draw_at": in_days(3).isoformat()})

    assert (await post(client, f"rooms/{ROOM}/close")).status_code == 200
    closed = await get_room(session, ROOM)
    assert closed.is_closed and closed.closed_at and TaskScheduler().get_all_tasks() == []
    assert "closed the room" in tg.last_text(U3)
    refused = await post(client, f"rooms/{ROOM}/draw", {"draw_at": in_days(3).isoformat()})
    assert refused.status_code == 409 and refused.json()["detail"] == "closed"

    assert (await post(client, f"rooms/{ROOM}/reopen")).status_code == 200
    assert (await get_room(session, ROOM)).is_closed is False
    assert (await post(client, f"rooms/{ROOM}/reopen")).json()["detail"] == "open"


async def test_nothing_changes_after_the_draw(client, room, session):  # noqa: F811
    session.add(GameResult(room_id=room.id, sender_id=U1, recipient_id=U3))
    room.is_closed = True
    await session.commit()
    for path, body in (("draw", {"draw_at": in_days(1).isoformat()}), ("draw/cancel", None),
                       ("close", None), ("reopen", None)):
        response = await post(client, f"rooms/{ROOM}/{path}", body)
        assert response.status_code == 409 and response.json()["detail"] == "drawn", path


async def test_a_blocked_user_cannot_use_the_bot(client, tg, room, session):  # noqa: F811
    assert (await post(client, f"users/{U3}/ban", {"banned": True})).json() == {"banned": True}
    details = (await client.get(f"/admin/api/users/{U3}", headers=auth())).json()
    assert details["banned"] is True and [r["number"] for r in details["in_rooms"]] == [ROOM]

    await tg.send(U3, "/start")
    assert "restricted your access" in tg.last_text(U3)
    sent = len(tg.messages(U3))
    await tg.click(U3, f"room_menu_{ROOM}")
    assert len(tg.messages(U3)) == sent, "a button only shows an alert"
    await tg.send(U3, "/paysupport")
    assert "restricted" not in tg.last_text(U3), "questions about payments are still answered"
    assert U3 not in await StatsRepo(session).active_user_ids(), "no broadcasts"

    await post(client, f"users/{U3}/ban", {"banned": False})
    await tg.send(U3, "/start")
    assert "restricted" not in tg.last_text(U3)


async def test_a_payment_of_a_blocked_user_is_stored(client, tg, room, session):  # noqa: F811
    await post(client, f"users/{U3}/ban", {"banned": True})
    await tg.send(U3, successful_payment={
        "currency": "XTR", "total_amount": 100, "invoice_payload": "donate:100",
        "telegram_payment_charge_id": "paid", "provider_payment_charge_id": ""})
    assert [d["charge_id"] for d in await AdminSearchRepo(session).donations()] == ["paid"]


async def test_a_blocked_user_takes_no_part_in_the_draw(client, tg, room, session):  # noqa: F811
    alice = await get_user(session, U1)
    alice.encrypted_address = alice.encrypted_number = None  # not real ciphertext in the fixture
    await session.commit()
    await post(client, f"users/{U3}/ban", {"banned": True})
    await send_result_of_game(ROOM)
    pairs = await game_results(session, ROOM)
    assert {p.sender_id for p in pairs} == {p.recipient_id for p in pairs} == {U1, SUPER, ADMIN}


async def test_an_administrator_cannot_be_blocked(client, users, session):  # noqa: F811
    for user in (ADMIN, SUPER):
        response = await post(client, f"users/{user}/ban", {"banned": True})
        assert response.status_code == 409 and response.json()["detail"] == "is_admin"
        assert (await get_user(session, user)).banned_at is None


async def test_a_donation_is_refunded_once(client, tg, users, session):  # noqa: F811
    session.add(Donation(user_id=U1, amount=250, telegram_charge_id="charge-1"))
    await session.commit()
    (donation,) = (await client.get("/admin/api/donations", headers=auth())).json()
    assert donation["amount"] == 250 and donation["donor"]["user_id"] == U1 and donation["refunded_at"] is None

    path = f"donations/{donation['id']}/refund"
    assert (await post(client, path)).status_code == 200
    refunds = [r for r in tg.api.requests if type(r).__name__ == "RefundStarPayment"]
    assert [(r.user_id, r.telegram_payment_charge_id) for r in refunds] == [(U1, "charge-1")]
    assert "250" in tg.last_text(U1), "the donor is told"
    again = await post(client, path)
    assert again.status_code == 409 and again.json()["detail"] == "refunded"
    assert (await post(client, "donations/999/refund")).status_code == 404


async def test_the_lists_come_in_pages(client, users, session):  # noqa: F811
    for number in range(40):
        await make_user(session, 5000 + number, first_name="Paged")
    pages = [(await client.get("/admin/api/users", params={"q": "Paged", "offset": offset}, headers=auth())).json()
             for offset in (0, 30, 60)]
    assert [len(page) for page in pages] == [30, 10, 0]
    assert len({u["user_id"] for page in pages for u in page}) == 40
