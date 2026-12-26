"""Dumps of PostgreSQL and Redis and their restoring, over the network with the clients of the databases."""
import gzip
import os
import secrets
import shutil
import socket
import subprocess
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from santa_backup.destinations import last_line
from santa_backup.errors import BackupError

DUMP_END = b'PostgreSQL database dump complete'
RESTORE_PORT = 6390
RESTORE_TIMEOUT = 600


def _database() -> str:
    return os.environ['DATABASE_NAME']


def _pg_env() -> dict[str, str]:
    return {**os.environ, 'PGHOST': os.getenv('DATABASE_HOST') or 'db', 'PGPORT': os.getenv('DATABASE_PORT') or '5432',
            'PGUSER': os.environ['DATABASE_USER'], 'PGPASSWORD': os.getenv('DATABASE_PASSWORD', ''),
            'PGCONNECT_TIMEOUT': '15'}


def _pg(*command: str) -> str:
    result = subprocess.run(command, env=_pg_env(), capture_output=True, text=True)
    if result.returncode:
        raise BackupError(f'PostgreSQL: {last_line(result.stderr)}')
    return result.stdout.strip()


def dump_postgres(target: Path) -> None:
    tail = b''
    with tempfile.TemporaryFile() as errors, gzip.open(target, 'wb') as archive:
        with subprocess.Popen(['pg_dump', '--clean', '--if-exists', '-d', _database()], env=_pg_env(),
                              stdout=subprocess.PIPE, stderr=errors) as process:
            while chunk := process.stdout.read(1 << 20):
                archive.write(chunk)
                tail = (tail + chunk)[-1000:]
        if process.returncode:
            errors.seek(0)
            raise BackupError(f'PostgreSQL dump: {last_line(errors.read().decode(errors="replace"))}')
    if DUMP_END not in tail:
        raise BackupError('PostgreSQL dump is not complete')


def _is_in_use(name: str) -> bool:
    names = _pg('psql', '-d', 'postgres', '-At', '-c',
                "select datname from pg_stat_activity where backend_type = 'client backend'")
    return name in names.splitlines()


def restore_postgres(source: Path) -> None:
    """The dump is loaded into a new database first: when it is broken, the current one stays as it is."""
    name = _database()
    if _is_in_use(name):
        raise BackupError('the bot is connected to the database, stop it first: docker compose stop backend')
    new = f'{name}_restore'
    _pg('dropdb', '--if-exists', '--force', new)
    _pg('createdb', new)
    try:
        with gzip.open(source) as archive, tempfile.TemporaryFile() as errors:
            with subprocess.Popen(['psql', '-q', '-d', new, '-v', 'ON_ERROR_STOP=1'], env=_pg_env(),
                                  stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=errors) as process:
                try:
                    shutil.copyfileobj(archive, process.stdin)
                    process.stdin.close()
                except BrokenPipeError:
                    pass  # psql stopped at an error: reported below
            if process.returncode:
                errors.seek(0)
                raise BackupError(f'the dump was not loaded: {last_line(errors.read().decode(errors="replace"))}')
    except (OSError, EOFError) as error:
        _pg('dropdb', '--if-exists', '--force', new)
        raise BackupError(f'the dump cannot be read: {error}') from error
    except BackupError:
        _pg('dropdb', '--if-exists', '--force', new)
        raise
    _pg('dropdb', '--if-exists', '--force', name)
    _pg('psql', '-q', '-d', 'postgres', '-c', f'ALTER DATABASE {_quoted(new)} RENAME TO {_quoted(name)}')


def _quoted(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _redis(*args: str, host: str | None = None, port: str | None = None, password: str | None = None) -> str:
    password = os.getenv('REDIS_PASSWORD', '') if password is None else password
    env = {**os.environ, 'REDISCLI_AUTH': password} if password else dict(os.environ)
    result = subprocess.run(['redis-cli', '-e', '-h', host or os.getenv('REDIS_HOST') or 'redis',
                             '-p', port or os.getenv('REDIS_PORT') or '6379', *args],
                            env=env, capture_output=True, text=True, timeout=RESTORE_TIMEOUT)
    if result.returncode:
        raise BackupError(f'Redis: {last_line(result.stderr or result.stdout)}')
    return result.stdout.strip()


def dump_redis(target: Path) -> None:
    snapshot = target.with_suffix('')
    _redis('ping')
    _redis('--rdb', str(snapshot))
    _check_rdb(snapshot)
    with snapshot.open('rb') as src, gzip.open(target, 'wb') as dst:
        shutil.copyfileobj(src, dst)
    snapshot.unlink()


def _check_rdb(snapshot: Path) -> None:
    if subprocess.run(['redis-check-rdb', str(snapshot)], capture_output=True).returncode:
        raise BackupError('the snapshot of Redis is damaged')


def restore_redis(source: Path) -> int:
    """
    The snapshot is opened by a Redis of this container, and the real one copies it as its replica for a moment:
    no access to its files, its AOF is rewritten by itself. Returns the number of the keys in the database of the bot.
    """
    with tempfile.TemporaryDirectory() as folder:
        snapshot = Path(folder) / 'dump.rdb'
        try:
            with gzip.open(source) as src, snapshot.open('wb') as dst:
                shutil.copyfileobj(src, dst)
        except (OSError, EOFError) as error:
            raise BackupError(f'the snapshot cannot be read: {error}') from error
        _check_rdb(snapshot)
        password = secrets.token_hex(16)
        config = Path(folder) / 'redis.conf'
        config.write_text(f'dir {folder}\nport {RESTORE_PORT}\nrequirepass {password}\nappendonly no\nsave ""\n')
        with subprocess.Popen(['redis-server', str(config)], stdout=subprocess.DEVNULL) as server:
            try:
                _wait(lambda: _answers(password), 'the snapshot was not opened')
                _copy_from(password)
            finally:
                server.terminate()
    return int(_redis('-n', os.getenv('REDIS_DB') or '0', 'dbsize'))


def _answers(password: str) -> bool:
    try:
        return _redis('ping', host='127.0.0.1', port=str(RESTORE_PORT), password=password) == 'PONG'
    except BackupError:
        return False


def _copy_from(password: str) -> None:
    address = _own_address()
    try:
        _redis('config', 'set', 'masterauth', password)
        _redis('replicaof', address, str(RESTORE_PORT))
        _wait(lambda: 'master_link_status:up' in _redis('info', 'replication'), 'Redis did not copy the snapshot')
    finally:
        _redis('replicaof', 'no', 'one')
        _redis('config', 'set', 'masterauth', '')
    _wait(lambda: 'aof_rewrite_in_progress:1' not in _redis('info', 'persistence'), 'Redis did not write its AOF')


def _own_address() -> str:
    """The address of this container in the network of Redis."""
    target = (os.getenv('REDIS_HOST') or 'redis', int(os.getenv('REDIS_PORT') or '6379'))
    with socket.create_connection(target, timeout=15) as connection:
        return connection.getsockname()[0]


def _wait(ready: Callable[[], bool], message: str) -> None:
    deadline = time.monotonic() + RESTORE_TIMEOUT
    while not ready():
        if time.monotonic() > deadline:
            raise BackupError(message)
        time.sleep(1)


DUMPS = {'postgres': dump_postgres, 'redis': dump_redis}


def check_postgres() -> None:
    _pg('psql', '-d', _database(), '-Atc', 'select 1')


def check_redis() -> None:
    _redis('ping')
