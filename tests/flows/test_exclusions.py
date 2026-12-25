"""The owner excludes pairs of members from drawing each other; the draw keeps to them."""
from types import SimpleNamespace

from app.bot.communication.result_mailing import draw_pairs, send_result_of_game
from app.core.database.repo.exclusions import ExclusionRepo
from app.core.draw import random_cycle
from tests.factories import game_results, make_room, make_user

OWNER, B, C, D = 1001, 2002, 3003, 4004
ROOM = 791555


async def _room(session, members=(B, C, D), **fields):
    for uid, name in ((OWNER, "Olga"), (B, "Boris"), (C, "Chloe"), (D, "Dan")):
        await make_user(session, uid, language="eng", first_name=name, last_name=None, username=None)
    await make_room(session, owner_id=OWNER, number=ROOM, name="Family", members=members, **fields)


async def _pairs(session):
    return await ExclusionRepo(session).pairs(ROOM)


async def test_owner_adds_an_exclusion(tg, session):
    await _room(session)
    await tg.click(OWNER, f"room_member-list_{ROOM}")
    await tg.click(OWNER, f"room_exclusions_{ROOM}")
    assert "No exclusions yet" in tg.last_text(OWNER)

    await tg.click(OWNER, f"room_excl-add_{ROOM}")
    await tg.click(OWNER, f"room_excl-a-{C}_{ROOM}")
    assert "Chloe" in tg.last_text(OWNER)
    assert f"room_excl-b-{C}-{C}_{ROOM}" not in tg.callback_data(OWNER), "nobody is excluded from themselves"
    await tg.click(OWNER, f"room_excl-b-{C}-{B}_{ROOM}")

    assert await _pairs(session) == [(B, C)]
    assert "Boris ↔ Chloe" in tg.last_text(OWNER)
    assert f"room_excl-del-{B}-{C}_{ROOM}" in tg.callback_data(OWNER)


async def test_an_excluded_partner_is_not_offered_again(tg, session):
    await _room(session)
    await ExclusionRepo(session).add(ROOM, B, C)
    await tg.click(OWNER, f"room_exclusions_{ROOM}")
    await tg.click(OWNER, f"room_excl-add_{ROOM}")
    await tg.click(OWNER, f"room_excl-a-{B}_{ROOM}")
    assert f"room_excl-b-{B}-{C}_{ROOM}" not in tg.callback_data(OWNER)
    assert f"room_excl-b-{B}-{D}_{ROOM}" in tg.callback_data(OWNER)


async def test_owner_removes_an_exclusion(tg, session):
    await _room(session)
    await ExclusionRepo(session).add(ROOM, B, C)
    await tg.click(OWNER, f"room_exclusions_{ROOM}")
    await tg.click(OWNER, f"room_excl-del-{B}-{C}_{ROOM}")
    assert await _pairs(session) == []
    assert "No exclusions yet" in tg.last_text(OWNER)


async def test_an_exclusion_that_makes_the_draw_impossible_is_refused(tg, session):
    # three players form one cycle in which everyone neighbours everyone
    await _room(session, members=(B, C))
    await tg.click(OWNER, f"room_exclusions_{ROOM}")
    await tg.click(OWNER, f"room_excl-b-{B}-{C}_{ROOM}")
    assert await _pairs(session) == []
    assert "the draw won't work" in tg.last_text(OWNER)


async def test_a_forged_pair_with_a_stranger_is_ignored(tg, session):
    await _room(session)
    await make_user(session, 9009)
    await tg.click(OWNER, f"room_exclusions_{ROOM}")
    await tg.click(OWNER, f"room_excl-b-{B}-9009_{ROOM}")
    assert await _pairs(session) == []


async def test_a_member_cannot_add_exclusions(tg, session):
    await _room(session)
    await tg.click(B, f"room_excl-b-{B}-{C}_{ROOM}")
    assert await _pairs(session) == []


async def test_no_exclusions_after_the_draw(tg, session):
    await _room(session, is_closed=True)
    await tg.click(OWNER, f"room_member-list_{ROOM}")
    assert f"room_exclusions_{ROOM}" not in tg.callback_data(OWNER)
    await tg.click(OWNER, f"room_excl-b-{B}-{C}_{ROOM}")
    assert await _pairs(session) == []


async def test_a_pair_with_a_member_who_left_does_not_count(tg, session):
    await _room(session)
    await ExclusionRepo(session).add(ROOM, B, C)
    await tg.click(C, f"room_exit_{ROOM}")
    assert await _pairs(session) == []


async def test_the_draw_keeps_the_exclusions(tg, session):
    await _room(session)
    await ExclusionRepo(session).add(ROOM, OWNER, B)
    await ExclusionRepo(session).add(ROOM, C, D)
    # four players, two exclusions: the only cycles are OWNER-C-B-D and its reverse
    await send_result_of_game(room_number=ROOM)
    pairs = {(row.sender_id, row.recipient_id) for row in await game_results(session, ROOM)}
    assert len(pairs) == 4
    assert not pairs & {(OWNER, B), (B, OWNER), (C, D), (D, C)}


def _players(*ids):
    return [SimpleNamespace(user=SimpleNamespace(user_id=uid)) for uid in ids]


def test_draw_pairs_never_pair_the_excluded():
    excluded = {frozenset((1, 2)), frozenset((3, 4))}
    for _ in range(200):
        pairs = draw_pairs(_players(1, 2, 3, 4, 5), excluded)
        given = {(santa.user.user_id, recipient.user.user_id) for santa, recipient in pairs}
        assert len(given) == 5
        assert not given & {(1, 2), (2, 1), (3, 4), (4, 3)}


def test_impossible_exclusions_are_ignored_not_fatal():
    pairs = draw_pairs(_players(1, 2, 3), {frozenset((1, 2))})
    assert sorted(santa.user.user_id for santa, _ in pairs) == [1, 2, 3]
    assert sorted(recipient.user.user_id for _, recipient in pairs) == [1, 2, 3]


def _given(pairs):
    return {(santa.user.user_id, recipient.user.user_id) for santa, recipient in pairs}


def test_an_exclusion_matters_more_than_a_repeated_pair():
    # without 1-2 and 3-4 only 1-3-2-4 and its reverse are left, and each has a pair of the game before
    excluded = {frozenset((1, 2)), frozenset((3, 4))}
    repeats = {(1, 3), (1, 4)}
    for _ in range(50):
        given = _given(draw_pairs(_players(1, 2, 3, 4), excluded, repeats))
        assert not any(frozenset(pair) in excluded for pair in given)


def test_repeats_are_avoided_even_when_the_exclusions_cannot_be_kept():
    for _ in range(50):
        assert _given(draw_pairs(_players(1, 2, 3), {frozenset((1, 2))}, {(1, 2), (2, 3), (3, 1)})) \
            == {(2, 1), (3, 2), (1, 3)}


def test_a_cycle_is_found_when_random_orders_rarely_fit():
    # player 0 may neighbour only 8 and 9
    ids = list(range(10))
    excluded = {frozenset((0, other)) for other in range(1, 8)}
    cycle = random_cycle(ids, excluded)
    assert sorted(cycle) == ids
    position = cycle.index(0)
    assert {cycle[position - 1], cycle[(position + 1) % 10]} == {8, 9}


def test_no_cycle_when_a_player_may_neighbour_one_other():
    excluded = {frozenset((0, other)) for other in range(1, 9)}
    assert random_cycle(list(range(10)), excluded) is None
