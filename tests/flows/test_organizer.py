"""An owner who only organizes the room: takes no part in the draw, still runs the room."""
from datetime import datetime, timedelta

from sqlalchemy import select

from app.bot.communication.draw_reminder import send_draw_reminder
from app.bot.communication.result_mailing import send_result_of_game
from app.bot.communication.room_notices import tell_owner_about_member
from app.bot.states.rooms_states import CreateRoom
from app.core.database.models import DELIVERY_IN_PERSON, Room, User
from app.core.database.repo.rooms import RoomRepo
from app.core.scheduler.operations import TaskScheduler, room_task_id
from tests.factories import game_results, make_room, make_user, member_ids, wish_of

OWNER, U2, U3, U4, U5 = 1001, 2002, 3003, 4004, 5005
ROOM = 791555


def job():
    """A job function the RedisJobStore can store by reference."""


async def _room(session, players=(U2, U3, U4), wishes=None, **fields) -> Room:
    await make_user(session, OWNER, language="eng", first_name="Olga")
    for uid in players:
        await make_user(session, uid, language="eng", first_name=f"Player{uid}")
    if wishes is None:
        wishes = {uid: f"wish of {uid}" for uid in players}
    # in person: only the wishes make a player ready
    fields.setdefault("delivery_mode", DELIVERY_IN_PERSON)
    return await make_room(session, owner_id=OWNER, number=ROOM, name="Team", members=players,
                           wishes=wishes, owner_plays=False, **fields)


async def _get(session, number=ROOM) -> Room:
    session.expire_all()
    return (await session.execute(select(Room).where(Room.number == number))).scalar_one()


async def test_the_owner_chooses_to_only_organize(tg, session):
    await make_user(session, OWNER, language="eng")
    await tg.click(OWNER, "menu_create_new_room")
    await tg.send(OWNER, "Team")
    await tg.send(OWNER, "20 USD")
    await tg.click(OWNER, "create_delivery_mail")
    assert "take part in the draw yourself" in tg.last_text(OWNER)

    await tg.click(OWNER, "create_owner_organizes")

    assert await tg.state(OWNER) is None, "no wish is asked"
    room = (await session.execute(select(Room))).scalar_one()
    assert room.owner_plays is False
    assert await member_ids(session, room.number) == {OWNER}
    assert await wish_of(session, OWNER, room.number) is None
    texts = [m.text for m in tg.messages(OWNER)]
    assert any("is ready" in t for t in texts)
    assert "nothing to fill in" in texts[-1] and "where to send" not in texts[-1]


async def test_text_instead_of_the_choice_is_removed(tg, session):
    await make_user(session, OWNER, language="eng")
    await tg.click(OWNER, "menu_create_new_room")
    await tg.send(OWNER, "Team")
    await tg.send(OWNER, "20 USD")
    await tg.click(OWNER, "create_delivery_mail")

    await tg.send(OWNER, "yes")

    assert await tg.state(OWNER) == CreateRoom.waiting_for_owner_plays.state


async def test_the_draw_is_among_the_players_and_the_organizer_is_told(tg, session):
    await _room(session)

    await send_result_of_game(room_number=ROOM)

    results = await game_results(session, ROOM)
    assert {r.sender_id for r in results} == {U2, U3, U4} == {r.recipient_id for r in results}
    (notice,) = tg.messages(OWNER)
    assert "The draw in “Team” has taken place" in notice.text and "recipients: 3" in notice.text
    assert "<tg-spoiler>" not in notice.text


async def test_the_organizer_learns_who_was_left_out(tg, session):
    await _room(session, players=(U2, U3, U4, U5))
    tg.api.blocked.add(U5)

    await send_result_of_game(room_number=ROOM)

    assert {r.sender_id for r in await game_results(session, ROOM)} == {U2, U3, U4}
    done, left_out = tg.messages(OWNER)
    assert "recipients: 3" in done.text
    assert "took place without" in left_out.text and "Player5005" in left_out.text


async def test_the_organizer_is_not_counted_among_the_players(tg, session):
    """Two players and the organizer: too few for a draw."""
    await _room(session, players=(U2, U3))

    await send_result_of_game(room_number=ROOM)

    assert await game_results(session, ROOM) == []
    assert (await _get(session)).is_closed
    assert "The draw in “Team” didn't happen" in tg.last_text(OWNER)


async def test_the_start_screen_counts_only_the_players(tg, session):
    await _room(session, players=(U2, U3))

    await tg.click(OWNER, f"room_start-game_{ROOM}")

    assert f"room_change-game-dt_{ROOM}" in tg.callback_data(OWNER)
    assert f"change_time_zone_{ROOM}" not in tg.callback_data(OWNER), "the 'too few players' screen"


async def test_the_reminder_counts_only_the_players(tg, session):
    await _room(session, wishes={U2: "socks", U4: "tea"})
    TaskScheduler().add_task(job, datetime.now() + timedelta(hours=20), room_task_id(ROOM))

    await send_draw_reminder(room_number=ROOM)

    summary = tg.last_text(OWNER)
    assert "<b>2</b> of <b>3</b> players" in summary, summary
    assert "Player3003" in summary
    assert "you" not in summary.lower().split("player3003")[-1], "nothing is asked of the organizer"


async def test_the_members_list_shows_the_organizer_apart_from_the_players(tg, session):
    await _room(session)

    await tg.click(OWNER, f"room_member-list_{ROOM}")

    lines = tg.last_text(OWNER).splitlines()
    organizer_line = next(line for line in lines if "Olga" in line)
    assert "👑" in organizer_line and "not in the draw" in organizer_line
    assert "✅" not in organizer_line and "⚠️" not in organizer_line
    numbered = [line for line in lines if line[:1].isdigit()]
    assert len(numbered) == 3 and "Olga" not in "".join(numbered), "only the players are numbered"
    assert lines.index(organizer_line) > lines.index(numbered[-1])


async def test_an_owner_who_plays_stays_in_the_list_of_the_players(tg, session):
    await _room(session)
    room = await _get(session)
    room.owner_plays = True
    await session.commit()

    await tg.click(OWNER, f"room_member-list_{ROOM}")

    text = tg.last_text(OWNER)
    owner_line = next(line for line in text.splitlines() if "Olga" in line)
    assert owner_line[0].isdigit() and "👑" in owner_line and "not in the draw" not in text


async def test_a_room_with_the_organizer_alone_has_no_players(tg, session):
    await _room(session, players=())

    await tg.click(OWNER, f"room_member-list_{ROOM}")

    text = tg.last_text(OWNER)
    assert "Nobody yet" in text and "✅" not in text, text
    assert any("Olga" in line and "not in the draw" in line for line in text.splitlines())
    assert not {f"room_nudge_{ROOM}", f"room_exclusions_{ROOM}", f"room_remove-member_{ROOM}"} & set(
        tg.callback_data(OWNER))
    assert await RoomRepo(session).count_players(ROOM) == 0

    await tg.click(OWNER, f"room_start-game_{ROOM}")
    assert "at least 3" in tg.last_text(OWNER)


async def test_the_notices_count_the_players_only(tg, session):
    room = await _room(session)
    player = await session.get(User, U2)

    await tell_owner_about_member(session, room, player, joined=True)
    assert "Players now: 3." in tg.last_text(OWNER)

    room.owner_plays = True
    await session.commit()
    await tell_owner_about_member(session, room, player, joined=True)
    assert "Players now: 4." in tg.last_text(OWNER)


async def test_the_reminder_warns_when_too_few_players_are_left(tg, session):
    await _room(session, players=())
    TaskScheduler().add_task(job, datetime.now() + timedelta(hours=20), room_task_id(ROOM))

    await send_draw_reminder(ROOM)

    text = tg.last_text(OWNER)
    assert "at least 3" in text and "everyone" not in text.lower(), text


async def test_the_organizer_cannot_be_excluded(tg, session):
    await _room(session)

    await tg.click(OWNER, f"room_exclusions_{ROOM}")
    await tg.click(OWNER, f"room_excl-add_{ROOM}")

    assert not any(str(OWNER) in data for data in tg.callback_data(OWNER))


async def test_the_open_room_menu_of_the_organizer(tg, session):
    await _room(session)

    await tg.click(OWNER, f"room_menu_{ROOM}")

    assert "You organize this room" in tg.last_text(OWNER)
    assert f"room_show-wish_{ROOM}" not in tg.callback_data(OWNER)
    assert f"room_member-list_{ROOM}" in tg.callback_data(OWNER)


async def test_the_finished_room_of_the_organizer(tg, session):
    await _room(session)
    await send_result_of_game(room_number=ROOM)

    await tg.click(OWNER, f"room_menu_{ROOM}")

    text = tg.last_text(OWNER)
    assert "You organized it" in text and "couldn't reach you" not in text
    assert "0 of 3 handed over · 0 of 3 received" in text, "the progress of the gifts"
    assert f"room_reveal_{ROOM}" in tg.callback_data(OWNER)
    assert f"room_closed-con-san_{ROOM}" not in tg.callback_data(OWNER)


async def test_the_owner_switches_between_playing_and_organizing(tg, session):
    await _room(session)
    await tg.click(OWNER, f"room_config_{ROOM}")
    assert f"room_owner-plays_{ROOM}" in tg.callback_data(OWNER)

    await tg.click(OWNER, f"room_owner-plays_{ROOM}")
    assert (await _get(session)).owner_plays is True
    assert "You take part in the draw now" in tg.last_text(OWNER)

    await tg.click(OWNER, f"room_owner-plays_{ROOM}")
    assert (await _get(session)).owner_plays is False
    assert "You only organize the room now" in tg.last_text(OWNER)


async def test_no_switch_after_the_draw(tg, session):
    await _room(session)
    await send_result_of_game(room_number=ROOM)

    await tg.click(OWNER, f"room_config_{ROOM}")

    assert f"room_owner-plays_{ROOM}" not in tg.callback_data(OWNER)


async def test_an_organizer_hands_the_room_over_and_leaves_it(tg, session):
    await _room(session)
    await tg.click(OWNER, f"room_change-owner_{ROOM}")

    await tg.send(OWNER, "@user2002")

    room = await _get(session)
    assert room.owner_id == U2 and room.owner_plays is True
    assert await member_ids(session, ROOM) == {U2, U3, U4}
    assert "you have left it" in tg.last_text(OWNER)
    assert tg.callback_data(OWNER) == ["root_menu"]


async def test_a_playing_owner_hands_the_room_over_and_stays(tg, session):
    await make_user(session, OWNER, language="eng", first_name="Olga")
    await make_user(session, U2, language="eng")
    await make_room(session, owner_id=OWNER, number=ROOM, members=(U2,))
    await tg.click(OWNER, f"room_change-owner_{ROOM}")

    await tg.send(OWNER, "@user2002")

    assert await member_ids(session, ROOM) == {OWNER, U2}
    assert "you stay in it" in tg.last_text(OWNER)


async def test_play_again_keeps_the_organizer_out_of_the_draw(tg, session):
    await _room(session)
    await send_result_of_game(room_number=ROOM)

    await tg.click(OWNER, f"room_play-again-yes_{ROOM}")

    rooms = (await session.execute(select(Room).where(Room.number != ROOM))).scalars().all()
    (new_room,) = rooms
    assert new_room.owner_plays is False
    assert await wish_of(session, OWNER, new_room.number) is None
