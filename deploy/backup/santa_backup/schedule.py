"""The daily backups: the main process of the container."""
import time as clock
from collections.abc import Callable
from datetime import datetime, time, timedelta
from pathlib import Path

from santa_backup import config, metrics
from santa_backup.alerts import alert
from santa_backup.errors import ConfigError
from santa_backup.log import log

RETRY_AFTER = timedelta(hours=1)
DONE_FILE = metrics.DONE_FILE
HEALTH_FILE = Path('/tmp/backup-health')


def last_due(now: datetime, times: tuple[time, ...]) -> datetime:
    """The latest moment of the schedule that has already come."""
    today = [datetime.combine(now.date(), moment) for moment in times]
    past = [moment for moment in today if moment <= now]
    return past[-1] if past else datetime.combine(now.date() - timedelta(days=1), times[-1])


class Scheduler:
    """
    A backup missed while the computer was off is made at the start. What failed is tried again every hour until
    the next backup is due; the administrator hears about it once.
    """

    def __init__(self, run: Callable[[tuple], dict[str, str]], done_file: Path = DONE_FILE,
                 health_file: Path = HEALTH_FILE):
        self.run = run
        self.done_file = done_file
        self.health_file = health_file
        self.due: datetime | None = None
        # not changed in place: the thread of the metrics reads it
        self.failed: frozenset[str] = frozenset()
        self.retry_at: datetime | None = None
        self.config_error = ''

    def step(self, now: datetime) -> None:
        try:
            # read every time: a change of backup.json needs no restart
            settings = config.load()
        except ConfigError as error:
            if str(error) != self.config_error:
                self.config_error = str(error)
                log(str(error), 'ERROR')
                alert(str(error))
            self._health(str(error))
            return
        if self.config_error:
            self.config_error = ''
            self._health('')

        due = last_due(now, settings.times)
        first_try = due != self.due
        if first_try:
            self.due, self.failed, self.retry_at = due, frozenset(), None
            if self._done() >= due:
                self._health('')
                return
        elif self.retry_at is None or now < self.retry_at:
            return

        names = {destination.name for destination in settings.destinations}
        # after a failure only what has not got its copy; a dump that failed is missing everywhere
        chosen = self.failed if self.failed and self.failed <= names else names
        errors = self.run(tuple(d for d in settings.destinations if d.name in chosen))
        self.failed = frozenset(errors)
        if errors:
            text = '; '.join(f'{name}: {error}' for name, error in errors.items())
            self.retry_at = now + RETRY_AFTER
            self._health(text)
            if first_try:
                alert(text)
        else:
            self.retry_at = None
            self._health('')
            try:
                self.done_file.write_text(due.isoformat())
            except OSError as error:
                log(f'{self.done_file} is not written, a restart will repeat the backup: {error.strerror}', 'WARNING')

    def _done(self) -> datetime:
        try:
            return datetime.fromisoformat(self.done_file.read_text())
        except (OSError, ValueError):
            return datetime.min

    def _health(self, error: str) -> None:
        self.health_file.write_text(error)


def run_forever(run: Callable[[tuple], dict[str, str]]) -> None:
    log('The backups are scheduled. By hand: docker compose exec backup backup run')
    scheduler = Scheduler(run)
    metrics.serve(lambda: scheduler.failed | ({metrics.CONFIG} if scheduler.config_error else set()))
    while True:
        scheduler.step(datetime.now())
        clock.sleep(20)


def health() -> str:
    return HEALTH_FILE.read_text() if HEALTH_FILE.exists() else ''
