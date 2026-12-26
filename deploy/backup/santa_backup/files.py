"""The names of the backups: both files of one run carry the same time."""
import re
from datetime import datetime, timedelta

STAMP = '%Y%m%d_%H%M%S'
NAMES = {'postgres': 'postgres/db_backup_{}.sql.gz', 'redis': 'redis/redis_{}.rdb.gz'}
PATTERN = re.compile(r'(?:postgres/db_backup_(\d{8}_\d{6})\.sql\.gz|redis/redis_(\d{8}_\d{6})\.rdb\.gz)')


def file_name(database: str, stamp: str) -> str:
    return NAMES[database].format(stamp)


def stamp_of(name: str) -> str | None:
    """None: not a backup, never touched."""
    match = PATTERN.fullmatch(name)
    return (match[1] or match[2]) if match else None


def outdated(names: list[str], keep_days: int, now: datetime) -> list[str]:
    if not keep_days:
        return []
    limit = (now - timedelta(days=keep_days)).strftime(STAMP)
    return [name for name in names if (stamp := stamp_of(name)) and stamp < limit]
