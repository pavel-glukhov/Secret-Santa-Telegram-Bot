"""One backup and one restoring."""
import tempfile
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

from santa_backup.databases import DUMPS, restore_postgres, restore_redis
from santa_backup.destinations import Destination
from santa_backup.errors import BackupError
from santa_backup.files import NAMES, STAMP, file_name, outdated, stamp_of
from santa_backup.log import log


def back_up(destinations: Iterable[Destination]) -> dict[str, str]:
    """
    Dump both databases and copy the files to every destination. One that fails does not stop the others.
    Returns the errors: {name of the destination or of the database: text}.
    """
    now = datetime.now()
    errors: dict[str, str] = {}
    with tempfile.TemporaryDirectory() as folder:
        files: dict[str, Path] = {}
        for database, dump in DUMPS.items():
            name = file_name(database, now.strftime(STAMP))
            path = Path(folder) / Path(name).name
            try:
                dump(path)
                files[name] = path
                log(f'{database}: dumped, {path.stat().st_size} bytes')
            except (BackupError, OSError) as error:
                errors[database] = str(error)
        for destination in destinations if files else ():
            try:
                for name, path in files.items():
                    destination.put(path, name)
                log(f'{destination.name}: copied {", ".join(files)}')
                # the old copies go only after the new ones have arrived, and only when there is a full new pair
                if not errors.keys() & DUMPS.keys():
                    for name in outdated(destination.names(), destination.keep_days, now):
                        destination.remove(name)
                        log(f'{destination.name}: removed {name}')
            except (BackupError, OSError) as error:
                errors[destination.name] = str(error)
    for name, text in errors.items():
        log(f'{name}: {text}', 'ERROR')
    return errors


def stamps(destination: Destination) -> dict[str, list[str]]:
    """{time of a backup: its files}, the newest first."""
    found: dict[str, list[str]] = {}
    for name in destination.names():
        if stamp := stamp_of(name):
            found.setdefault(stamp, []).append(name)
    return dict(sorted(found.items(), reverse=True))


def restore(destination: Destination, stamp: str, databases: Iterable[str]) -> None:
    found = stamps(destination)
    if stamp == 'latest':
        # the newest one that has everything asked for
        stamp = next((s for s, names in found.items() if all(file_name(d, s) in names for d in databases)), '')
    names = [file_name(database, stamp) for database in databases]
    if missing := [name for name in names if name not in found.get(stamp, [])]:
        raise BackupError(f'{destination.name}: no {", ".join(missing) if stamp else "backup"}, see: backup list')
    with tempfile.TemporaryDirectory() as folder:
        # everything is fetched before anything is replaced
        paths = {}
        for database, name in zip(databases, names, strict=True):
            paths[database] = Path(folder) / Path(name).name
            destination.get(name, paths[database])
        if 'postgres' in paths:
            restore_postgres(paths['postgres'])
            log(f'postgres: restored from {file_name("postgres", stamp)}')
        if 'redis' in paths:
            log(f'redis: restored from {file_name("redis", stamp)}, keys: {restore_redis(paths["redis"])}')


DATABASES = tuple(NAMES)
