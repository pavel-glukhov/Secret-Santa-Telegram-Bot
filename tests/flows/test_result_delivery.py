"""
A result of the draw that did not reach its Santa (403 or 400 after the
check before the draw): the owner is told, the result comes as soon as the
Santa writes to the bot, and the owner learns it has arrived.
"""
from sqlalchemy import select

from app.bot.communication.result_delivery import PENDING_KEY, deliver_pending, resync_pending
from app.bot.communication.result_mailing import send_result_of_game
from app.core.database.models import DELIVERY_IN_PERSON, GameResult, Room
from app.core.redis import get_redis_client
from tests.factories import make_room, make_user

OWNER, U2, U3, U4 = 1001, 2002, 3003, 4004
ROOM = 792333


async def _room(session, owner_plays=True):
    await make_user(session, OWNER, language="eng", first_name="Olga", last_name=None)
    for uid, name in ((U2, "Alice"), (U3, "Boris"), (U4, "<Dan & Co>")):
        await make_user(session, uid, language="eng", first_name=name, last_name=None)
    players = (U2, U3, U4)
    await make_room(session, owner_id=OWNER, number=ROOM, name="Family", members=players,
                    wishes={uid: f"wish of {uid}" for uid in (OWNER, *players)},
                    delivery_mode=DELIVERY_IN_PERSON, owner_plays=owner_plays)


async def _delivered(session) -> dict[int, bool]:
    session.expire_all()
    rows = await session.execute(
        select(GameResult.sender_id, GameResult.result_delivered_at)
        .join(Room, Room.id == GameResult.room_id).where(Room.number == ROOM))
    return {sender_id: delivered_at is not None for sender_id, delivered_at in rows.all()}


def _pending() -> set[int]:
    return {int(uid) for uid in get_redis_client().smembers(PENDING_KEY)}


def _results(tg, user_id) -> list[str]:
    return [m.text for m in tg.messages(user_id) if "Family" in m.text and "wish of" in m.text]


async def test_a_result_that_did_not_arrive_is_kept_and_the_owner_is_told(tg, session):
    await _room(session)
    tg.api.unreachable.add(U4)

    await send_result_of_game(room_number=ROOM)

    assert await _delivered(session) == {OWNER: True, U2: True, U3: True, U4: False}
    assert _pending() == {U4}
    notice = tg.last_text(OWNER)
    assert "did not reach" in notice and "&lt;Dan &amp; Co&gt;" in notice
    assert "Alice" not in notice and "Boris" not in notice


async def test_the_result_comes_when_the_santa_writes_to_the_bot(tg, session):
    await _room(session)
    tg.api.unreachable.add(U4)
    await send_result_of_game(room_number=ROOM)
    tg.api.unreachable.clear()

    await tg.send(U4, "/start")

    (result,) = _results(tg, U4)
    assert await _delivered(session) == {OWNER: True, U2: True, U3: True, U4: True}
    assert _pending() == set()
    assert "&lt;Dan &amp; Co&gt; has got the result" in tg.last_text(OWNER)

    await tg.click(U4, "root_menu", message_id=tg.messages(U4)[-1].message_id)
    assert len(_results(tg, U4)) == 1, "the result is sent once"


async def test_a_santa_who_blocked_the_bot_gets_it_after_unblocking(tg, session):
    await _room(session)
    # the check before the draw passes, the bot is blocked right after it
    tg.api.unreachable.add(U3)
    await send_result_of_game(room_number=ROOM)
    tg.api.unreachable.clear()
    tg.api.blocked.add(U3)

    await tg.send(U3, "hi")
    assert _pending() == {U3}, "still blocked: the result keeps waiting"

    tg.api.blocked.clear()
    await tg.send(U3, "/start")
    assert len(_results(tg, U3)) == 1
    assert _pending() == set()


async def test_an_organizer_is_told_and_learns_of_the_late_delivery(tg, session):
    await _room(session, owner_plays=False)
    tg.api.unreachable.add(U2)

    await send_result_of_game(room_number=ROOM)

    assert "did not reach" in tg.last_text(OWNER) and "Alice" in tg.last_text(OWNER)
    tg.api.unreachable.clear()
    await tg.send(U2, "/start")
    assert "Alice has got the result" in tg.last_text(OWNER)


async def test_no_notice_when_every_result_arrived(tg, session):
    await _room(session)
    await send_result_of_game(room_number=ROOM)
    assert len(tg.messages(OWNER)) == 1
    assert _pending() == set()


async def test_the_owner_sees_how_many_santas_wait_for_the_result(tg, session):
    await _room(session)
    tg.api.unreachable.update({U3, U4})
    await send_result_of_game(room_number=ROOM)

    await tg.send(OWNER, "/start")
    await tg.click(OWNER, f"room_menu_{ROOM}")

    assert "without their result: 2" in tg.last_text(OWNER)


async def test_the_waiting_santas_are_found_again_after_a_restart(tg, session):
    await _room(session)
    tg.api.unreachable.add(U4)
    await send_result_of_game(room_number=ROOM)
    get_redis_client().delete(PENDING_KEY)

    assert await resync_pending(session) == 1
    assert _pending() == {U4}


async def test_the_result_of_a_deleted_recipient_is_not_waited_for(tg, session):
    await _room(session)
    tg.api.unreachable.add(U4)
    await send_result_of_game(room_number=ROOM)
    result = (await session.execute(select(GameResult).where(GameResult.sender_id == U4))).scalar_one()
    result.recipient_id = None
    await session.commit()
    tg.api.unreachable.clear()

    assert await deliver_pending(U4, session) == 0
    assert _pending() == set()
    assert _results(tg, U4) == []


async def test_a_user_who_waits_for_nothing_costs_one_redis_check(tg, session):
    await make_user(session, U2, language="eng")
    assert await deliver_pending(U2, session) == 0
