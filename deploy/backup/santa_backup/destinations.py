"""Where the backups are copied to. Everything except a local folder goes through rclone."""
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from santa_backup.errors import BackupError

RCLONE_DIRECTORY_NOT_FOUND = 3
CHECK_FILE = '.santa-backup-check'


@dataclass(frozen=True)
class LocalFolder:
    name: str
    keep_days: int
    path: Path

    def put(self, source: Path, name: str) -> None:
        target = self.path / name
        partial = target.with_name(target.name + '.partial')
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            # an interrupted copy must not look like a backup
            with source.open('rb') as src, partial.open('wb') as dst:
                shutil.copyfileobj(src, dst)
                dst.flush()
                os.fsync(dst.fileno())
            partial.chmod(0o600)
            partial.replace(target)
        except OSError as error:
            partial.unlink(missing_ok=True)
            raise BackupError(f'cannot write to {self.path}: {error.strerror}') from error

    def get(self, name: str, target: Path) -> None:
        try:
            shutil.copyfile(self.path / name, target)
        except OSError as error:
            raise BackupError(f'cannot read {name}: {error.strerror}') from error

    def names(self) -> list[str]:
        return [path.relative_to(self.path).as_posix() for path in self.path.glob('*/*') if path.is_file()]

    def remove(self, name: str) -> None:
        try:
            (self.path / name).unlink(missing_ok=True)
        except OSError as error:
            raise BackupError(f'cannot delete {name}: {error.strerror}') from error


@dataclass(frozen=True)
class Rclone:
    name: str
    keep_days: int
    remote: str  # "<section of the config>:<folder>"
    config: str  # the text of rclone.conf

    def _run(self, *args: str) -> subprocess.CompletedProcess:
        # a copy of the config: rclone writes the refreshed token of OAuth to it
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / 'rclone.conf'
            config.touch(mode=0o600)
            config.write_text(self.config, encoding='utf-8')
            return subprocess.run(['rclone', '--config', str(config), '--contimeout', '30s', '--retries', '3', *args],
                                  capture_output=True, text=True)

    def _call(self, *args: str) -> str:
        result = self._run(*args)
        if result.returncode:
            raise BackupError(f'rclone {args[0]}: {last_line(result.stderr)}')
        return result.stdout

    def _path(self, name: str) -> str:
        return f'{self.remote}{"" if self.remote.endswith((":", "/")) else "/"}{name}'

    def put(self, source: Path, name: str) -> None:
        self._call('copyto', str(source), self._path(name))

    def get(self, name: str, target: Path) -> None:
        self._call('copyto', self._path(name), str(target))

    def names(self) -> list[str]:
        result = self._run('lsf', '--recursive', '--files-only', '--max-depth', '2', self.remote)
        if result.returncode == RCLONE_DIRECTORY_NOT_FOUND:
            return []
        if result.returncode:
            raise BackupError(f'rclone lsf: {last_line(result.stderr)}')
        return result.stdout.splitlines()

    def remove(self, name: str) -> None:
        self._call('deletefile', self._path(name))


Destination = LocalFolder | Rclone


def last_line(text: str) -> str:
    """The reason of a failure: without the time of rclone and the long parameters of the addresses."""
    lines = text.strip().splitlines()
    if not lines:
        return 'failed without a message'
    line = re.sub(r'^\d{4}/\d\d/\d\d \d\d:\d\d:\d\d [A-Z]+ *: *', '', lines[-1])
    return re.sub(r'\?[^\s"]{40,}', '', line)[:500]


def check(destination: Destination) -> None:
    """A file can be written, read back and deleted."""
    with tempfile.TemporaryDirectory() as folder:
        sent, received = Path(folder) / 'sent', Path(folder) / 'received'
        sent.write_text('ok')
        destination.put(sent, CHECK_FILE)
        destination.get(CHECK_FILE, received)
        destination.remove(CHECK_FILE)
        if received.read_text() != 'ok':
            raise BackupError('the file read back differs from the one written')
