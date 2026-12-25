"""The time of a draw: the owner chooses a day and a range, the minute inside the range is random."""
import random
from datetime import date, datetime, time, timedelta

TIME_RANGES = (
    ("00:00", "06:00"),
    ("06:00", "09:00"),
    ("09:00", "12:00"),
    ("12:00", "15:00"),
    ("15:00", "18:00"),
    ("18:00", "21:00"),
    ("21:00", "00:00"),
)


def parse_hhmm(value: str) -> time:
    if len(value) != 4 or not value.isdigit():
        raise ValueError(f"Invalid time: {value!r}")
    return time(int(value[:2]), int(value[2:]))


def _range_bounds(day: date, start: time, end: time) -> tuple[datetime, datetime]:
    """A range ending at or before its start (21:00-00:00) ends on the next day."""
    start_dt = datetime.combine(day, start)
    end_dt = datetime.combine(day, end)
    if end_dt <= start_dt:
        end_dt += timedelta(days=1)
    return start_dt, end_dt


def random_draw_time(day: date, start: time, end: time, now: datetime) -> datetime | None:
    """
    Random minute of the range on the given day that is still in the future
    (now is naive wall time), None if the range is already over.
    """
    start_dt, end_dt = _range_bounds(day, start, end)
    earliest = max(start_dt, now.replace(second=0, microsecond=0) + timedelta(minutes=1))
    if earliest >= end_dt:
        return None
    picked = datetime.combine(
        earliest.date(), time.fromisoformat(random_time(f"{earliest:%H:%M}", f"{end_dt:%H:%M}")))
    # the range may cross midnight (21:00-00:00 picked at 23:30)
    return picked if picked >= earliest else picked + timedelta(days=1)


def random_time(start_str: str, end_str: str) -> str:
    """Random "HH:MM" in [start_str, end_str); an end at or before the start is on the next day."""
    start_hour, start_minute = map(int, start_str.split(":"))
    end_hour, end_minute = map(int, end_str.split(":"))

    start_total_minutes = start_hour * 60 + start_minute
    end_total_minutes = end_hour * 60 + end_minute
    if end_total_minutes <= start_total_minutes:
        end_total_minutes += 24 * 60

    random_minutes = random.randint(start_total_minutes, end_total_minutes - 1)
    random_hour = (random_minutes // 60) % 24
    random_minute = random_minutes % 60

    return f"{random_hour:02d}:{random_minute:02d}"
