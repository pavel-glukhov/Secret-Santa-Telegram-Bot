"""Properties checked on generated data (hypothesis)."""
from hypothesis import given
from hypothesis import strategies as st

from app.bot.formatting import format_html
from app.bot.validation import TRACKING_MAX_LENGTH, parse_phone_number, parse_room_number, parse_tracking
from app.core.database.repo.admin_search import MAX_ROOM_NUMBER, _number
from app.core.draw import random_cycle
from tests.fake_telegram import rendered, validate_html

players = st.lists(st.integers(1, 10 ** 12), min_size=3, max_size=30, unique=True)


@given(players)
def test_a_draw_is_one_circle_of_all_the_players(ids):
    cycle = random_cycle(ids)
    assert sorted(cycle) == sorted(ids)


@given(players, st.data())
def test_excluded_pairs_never_draw_each_other(ids, data):
    pairs = data.draw(st.lists(st.sampled_from(ids), min_size=2, max_size=2, unique=True).map(frozenset))
    cycle = random_cycle(ids, {pairs})
    if cycle is None:
        assert len(ids) == 3, "one pair leaves no circle only among three players"
        return
    neighbours = {frozenset((a, b)) for a, b in zip(cycle, cycle[1:] + cycle[:1])}
    assert pairs not in neighbours


@given(st.lists(st.integers(1, 10 ** 12), min_size=3, max_size=30, unique=True))
def test_the_pairs_of_the_game_before_are_not_drawn_again(ids):
    """Always possible with the same players: at least the reverse circle has none of them."""
    before = set(zip(ids, ids[1:] + ids[:1]))
    cycle = random_cycle(ids, repeats=before)
    assert sorted(cycle) == sorted(ids)
    assert not before & set(zip(cycle, cycle[1:] + cycle[:1]))


@given(st.text())
def test_a_value_of_a_user_never_breaks_the_html(value):
    text = format_html("<b>{name}</b>", name=value)
    validate_html(text)
    assert rendered(text) == value


@given(st.text())
def test_any_text_is_a_number_the_database_takes_or_none(value):
    room = parse_room_number(value)
    assert room is None or 0 <= room <= MAX_ROOM_NUMBER
    found = _number(value, MAX_ROOM_NUMBER)
    assert found is None or 0 <= found <= MAX_ROOM_NUMBER
    phone = parse_phone_number(value)
    assert phone is None or phone == value.strip()


@given(st.text())
def test_a_tracking_number_fits_its_column_and_names_nobody(value):
    tracking = parse_tracking(value)
    assert tracking is None or (len(tracking) <= TRACKING_MAX_LENGTH and tracking.isascii()
                                and any(c.isdigit() for c in tracking))
