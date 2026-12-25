"""Draw time ranges."""
import random
from datetime import date, datetime, time

import pytest

from app.services.draw_time import random_draw_time

DAY = date(2026, 12, 20)


@pytest.mark.parametrize("start, end, now", [
    (time(9), time(12), datetime(2026, 12, 20, 8, 0)),
    (time(9), time(12), datetime(2026, 12, 20, 11, 30)),
    (time(21), time(0), datetime(2026, 12, 20, 23, 30)),
    (time(21), time(0), datetime(2026, 12, 20, 23, 58)),
])
def testrandom_draw_time_is_in_the_rest_of_the_range(start, end, now):
    random.seed(7)
    range_end = datetime.combine(DAY, end) if end > start else datetime.combine(date(2026, 12, 21), end)
    for _ in range(200):
        picked = random_draw_time(DAY, start, end, now)
        assert max(datetime.combine(DAY, start), now) < picked < range_end
        assert picked.second == 0


def test_range_that_is_over_gives_none():
    assert random_draw_time(DAY, time(9), time(12), datetime(2026, 12, 20, 11, 59)) is None
