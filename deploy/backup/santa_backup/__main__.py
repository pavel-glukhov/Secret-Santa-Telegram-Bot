"""
docker compose exec backup backup <command>

    run        make a backup now
    check      check backup.json, both databases and every destination, nothing is changed
    list       the backups in every destination
    restore    replace the current data with a backup (stop the bot first)
"""
import argparse
import contextlib
import fcntl
import sys
from collections.abc import Iterator

from santa_backup import config, databases, destinations, runs, schedule
from santa_backup.errors import BackupError
from santa_backup.log import log


@contextlib.contextmanager
def _alone(wait: bool = False) -> Iterator[None]:
    """The daily backup and a command by hand do not run at the same time."""
    with open('/tmp/backup.lock', 'w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        except BlockingIOError:
            raise BackupError('another backup or restoring is running, try again later') from None
        yield


def _scheduled(chosen: tuple) -> dict[str, str]:
    try:
        with _alone(wait=True):
            return runs.back_up(chosen)
    except Exception as error:  # the schedule must go on whatever happens
        log(f'{type(error).__name__}: {error}', 'ERROR')
        return {'backup': str(error) if isinstance(error, BackupError) else type(error).__name__}


def _check() -> int:
    settings = config.load()
    print('schedule:', ', '.join(f'{moment:%H:%M}' for moment in settings.times))
    checks = {'postgres': databases.check_postgres, 'redis': databases.check_redis}
    checks |= {d.name: lambda d=d: destinations.check(d) for d in settings.destinations}
    failed = 0
    for name, check in checks.items():
        try:
            check()
            print(f'{name}: ✅')
        except (BackupError, OSError) as error:
            failed = 1
            print(f'{name}: ❌ {error}')
    return failed


def _list() -> int:
    for destination in config.load().destinations:
        print(f'{destination.name}:')
        for stamp, names in runs.stamps(destination).items():
            print(f'  {stamp}  {", ".join(sorted(name.split("/")[0] for name in names))}')
    return 0


def _restore(args: argparse.Namespace) -> int:
    found = config.load().destinations
    names = [destination.name for destination in found]
    if args.source and args.source not in names:
        raise BackupError(f'no destination {args.source!r}, expected one of {", ".join(names)}')
    source = found[names.index(args.source)] if args.source else found[0]
    with _alone():
        runs.restore(source, args.backup, [args.only] if args.only else runs.DATABASES)
    print('Start the bot: docker compose up -d')
    return 0


def _run() -> int:
    with _alone():
        return 1 if runs.back_up(config.load().destinations) else 0


def main() -> int:
    parser = argparse.ArgumentParser(prog='backup', description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True, metavar='command')
    for name in ('run', 'check', 'list', 'schedule', 'health'):
        commands.add_parser(name)
    restore = commands.add_parser('restore')
    restore.add_argument('backup', help='the time of the backup from "backup list", or "latest"')
    restore.add_argument('--from', dest='source', help='the name of the destination (default: the first one)')
    restore.add_argument('--only', choices=runs.DATABASES, help='restore one database')
    args = parser.parse_args()
    try:
        match args.command:
            case 'run':
                return _run()
            case 'check':
                return _check()
            case 'list':
                return _list()
            case 'restore':
                return _restore(args)
            case 'schedule':
                schedule.run_forever(_scheduled)
            case 'health':
                if error := schedule.health():
                    print(error)
                    return 1
        return 0
    except BackupError as error:
        print(f'❌ {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
