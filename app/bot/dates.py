"""
Dates as the users see them: the same in every language and on every screen.
A typed date is read in the same form.
"""
from datetime import date, datetime

DATE_FORMAT = '%d.%m.%Y'
DATETIME_FORMAT = '%d.%m.%Y %H:%M'


def show_date(day: date) -> str:
    return day.strftime(DATE_FORMAT)


def show_datetime(moment: datetime) -> str:
    return moment.strftime(DATETIME_FORMAT)


def read_datetime(text: str) -> datetime:
    """DD.MM.YYYY HH:MM as the bot shows it, or ISO 8601 (2026-12-25 18:00); ValueError otherwise."""
    text = text.strip()
    try:
        return datetime.strptime(text, DATETIME_FORMAT)
    except ValueError:
        return datetime.fromisoformat(text)
