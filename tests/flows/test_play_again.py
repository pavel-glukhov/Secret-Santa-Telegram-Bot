""""Play again": a new room like the finished one, the former members are invited."""
from sqlalchemy import select

from app.bot.communication.result_mailing import send_result_of_game
from app.core.database.models import DELIVERY_IN_PERSON, GameResult, Room
from app.core.database.repo.rooms import RoomRepo
from tests.factories import game_results, get_room, make_room, make_user, member_ids, wish_of

OWNER, U2, U3 = 1001, 2002, 3003
ROOM = 791155


async def _room(session, drawn=True, **fields):
    await make_user(session, OWNER, language="eng", first_name="Olga")
    await make_user(session, U2, language="eng", first_name="Boris")
    await make_user(session, U3, language="ru", first_name="Vera")
    room = await make_room(session, owner_id=OWNER, number=ROOM, name="Family", budget="50 USD",
                           members=(U2, U3), wishes={OWNER: "books", U2: "socks"}, **fields)
    if drawn:
        for santa, recipient in ((OWNER, U2), (U2, U3), (U3, OWNER)):
            session.add(GameResult(room_id=room.id, sender_id=santa, recipient_id=recipient))
        room.is_closed = True
        await session.commit()
    return room


async def _new_rooms(session) -> list[Room]:
    session.expire_all()
    rows = await session.execute(select(Room).where(Room.owner_id == OWNER, Room.number != ROOM))
    return list(rows.scalars().all())


async def _play_again(tg):
    await tg.click(OWNER, f"room_play-again_{ROOM}")
    await tg.click(OWNER, f"room_play-again-yes_{ROOM}")


async def test_owner_is_offered_to_play_again_after_the_draw(tg, session):
    await _room(session)

    await tg.click(OWNER, f"room_menu_{ROOM}")
    assert f"room_play-again_{ROOM}" in tg.callback_data(OWNER)

    await tg.click(U2, f"room_menu_{ROOM}")
    assert f"room_play-again_{ROOM}" not in tg.callback_data(U2)


async def test_a_new_room_like_the_old_one_is_created(tg, session):
    await _room(session, delivery_mode=DELIVERY_IN_PERSON)

    await tg.click(OWNER, f"room_play-again_{ROOM}")
    assert "Play again?" in tg.last_text(OWNER)
    assert await _new_rooms(session) == [], "nothing happens before the confirmation"
    await tg.click(OWNER, f"room_play-again-yes_{ROOM}")

    [room] = await _new_rooms(session)
    assert (room.name, room.budget, room.delivery_mode) == ("Family", "50 USD", DELIVERY_IN_PERSON)
    assert not room.is_closed
    assert await member_ids(session, room.number) == {OWNER}, "former members are invited, not added"
    assert await wish_of(session, OWNER, room.number) == "books"
    assert "Invitations sent: 2" in tg.last_text(OWNER)
    assert f"room_menu_{room.number}" in tg.callback_data(OWNER)


async def test_former_members_get_an_invitation_they_can_accept(tg, session):
    await _room(session)

    await _play_again(tg)

    [room] = await _new_rooms(session)
    assert "Olga invites you" in tg.last_text(U2)
    assert "Играем ещё раз" in tg.last_text(U3)
    assert tg.callback_data(U2) == [f"room_invite_{room.number}"]

    await tg.click(U2, f"room_invite_{room.number}")
    await tg.send(U2, "Tea")
    assert await member_ids(session, room.number) == {OWNER, U2}


async def test_a_member_who_blocked_the_bot_is_not_counted(tg, session):
    await _room(session)
    tg.api.blocked.add(U3)

    await _play_again(tg)

    assert "Invitations sent: 1" in tg.last_text(OWNER)


async def test_the_room_limit_applies(tg, session):
    await _room(session)
    # the finished room takes no place: three open rooms fill the limit
    for n in range(3):
        await make_room(session, owner_id=OWNER, number=200000 + n)

    await tg.click(OWNER, f"room_play-again_{ROOM}")
    await tg.click(OWNER, f"room_play-again-yes_{ROOM}")

    assert len(await _new_rooms(session)) == 3, "only the rooms made before"
    assert tg.messages(U2) == []


async def test_not_before_the_draw(tg, session):
    await _room(session, drawn=False)

    await _play_again(tg)

    assert await _new_rooms(session) == []
    assert tg.messages(U2) == []


async def test_a_member_cannot_play_again(tg, session):
    await _room(session)

    await tg.click(U2, f"room_play-again-yes_{ROOM}")

    assert await _new_rooms(session) == []
    rows = await session.execute(select(Room).where(Room.owner_id == U2))
    assert rows.scalars().all() == []


async def test_the_pairs_of_the_finished_game_are_not_drawn_again(tg, session):
    before = {(OWNER, U2), (U2, U3), (U3, OWNER)}
    old_id = (await _room(session)).id
    await _play_again(tg)
    [room] = await _new_rooms(session)
    assert room.previous_id == old_id
    for user_id in (U2, U3):
        await tg.click(user_id, f"room_invite_{room.number}")
        await tg.send(user_id, "Tea")

    await send_result_of_game(room_number=room.number)

    drawn = {(row.sender_id, row.recipient_id) for row in await game_results(session, room.number)}
    assert len(drawn) == 3 and not drawn & before


async def test_the_new_room_outlives_the_finished_one(tg, session):
    await _room(session)
    await _play_again(tg)
    [room] = await _new_rooms(session)
    await RoomRepo(session).delete(ROOM)
    assert (await get_room(session, room.number)).previous_id is None
