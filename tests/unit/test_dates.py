"""Dates as the users see them and type them."""
import re
from datetime import date, datetime
from pathlib import Path

import pytest

from app.bot.dates import read_datetime, show_date, show_datetime

MOMENT = datetime(2026, 12, 5, 18, 0)


def test_dates_look_the_same_in_every_language():
    assert show_date(date(2026, 12, 5)) == "05.12.2026"
    assert show_datetime(MOMENT) == "05.12.2026 18:00"


@pytest.mark.parametrize("text", ["05.12.2026 18:00", "5.12.2026 18:00", " 05.12.2026 18:00\n", "2026-12-05 18:00"])
def test_typed_dates(text):
    assert read_datetime(text) == MOMENT


@pytest.mark.parametrize("text", ["", "tomorrow", "32.12.2026 18:00", "12/05/2026 18:00", "05.12.2026 25:00"])
def test_not_a_date(text):
    with pytest.raises(ValueError):
        read_datetime(text)


def test_nothing_shown_to_users_has_a_date_format_of_its_own():
    own = [str(path) for path in Path("app/bot").rglob("*.py") if path.name != "dates.py"
           and re.search(r"strftime\(", path.read_text(encoding="utf-8"))]
    assert own == []
