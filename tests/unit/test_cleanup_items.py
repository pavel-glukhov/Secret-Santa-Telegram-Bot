"""Draw time ranges, state names."""
import random
from datetime import date, datetime, time

import pytest

from app.bot.handlers.game.startgame_main import _random_draw_time
from app.bot.states.profiles_states import ChangePhoneNumber, ChangePhoneNuber

DAY = date(2026, 12, 20)


@pytest.mark.parametrize("start, end, now", [
    (time(9), time(12), datetime(2026, 12, 20, 8, 0)),
    (time(9), time(12), datetime(2026, 12, 20, 11, 30)),
    (time(21), time(0), datetime(2026, 12, 20, 23, 30)),
    (time(21), time(0), datetime(2026, 12, 20, 23, 58)),
])
def test_random_draw_time_is_in_the_rest_of_the_range(start, end, now):
    random.seed(7)
    range_end = datetime.combine(DAY, end) if end > start else datetime.combine(date(2026, 12, 21), end)
    for _ in range(200):
        picked = _random_draw_time(DAY, start, end, now)
        assert max(datetime.combine(DAY, start), now) < picked < range_end
        assert picked.second == 0


def test_range_that_is_over_gives_none():
    assert _random_draw_time(DAY, time(9), time(12), datetime(2026, 12, 20, 11, 59)) is None


def test_phone_state_has_the_correct_name_and_the_old_one_still_works():
    assert ChangePhoneNumber.waiting_for_phone_number.state == "ChangePhoneNumber:waiting_for_phone_number"
    assert ChangePhoneNuber is ChangePhoneNumber
