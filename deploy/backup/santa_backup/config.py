"""
/config/backup.json: when to back up and where to copy. Without the file: daily at 03:00, the folder BACKUP_ROOT.

Every secret is given either as a file next to backup.json ("..._file") or directly in it.
"""
import json
import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import time
from pathlib import Path

from santa_backup.destinations import Destination, LocalFolder, Rclone
from santa_backup.errors import ConfigError

CONFIG_DIR = Path('/config')
LOCAL_ROOT = '/backups'
EXTRA_ROOT = '/backups_extra'
COMMON = {'type', 'name', 'enabled', 'keep_days'}


@dataclass(frozen=True)
class Config:
    times: tuple[time, ...]
    destinations: tuple[Destination, ...]


def load(folder: Path = CONFIG_DIR) -> Config:
    path = folder / 'backup.json'
    if not path.exists():
        return parse({}, folder)
    try:
        data = json.loads(path.read_text(encoding='utf-8-sig'))
    except (OSError, UnicodeDecodeError) as error:
        raise ConfigError(f'backup.json cannot be read: {error}') from error
    except json.JSONDecodeError as error:
        raise ConfigError(f'backup.json is not valid JSON: {error}') from error
    return parse(data, folder)


def parse(data: dict, folder: Path) -> Config:
    if not isinstance(data, dict):
        raise ConfigError('backup.json must be an object {...}')
    _only(data, {'times', 'destinations'}, 'backup.json')
    items = data.get('destinations', [{'type': 'local'}])
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise ConfigError('"destinations" must be a list of objects')
    destinations = tuple(_destination(item, folder) for item in items if item.get('enabled', True) is not False)
    if not destinations:
        raise ConfigError('no destination is turned on')
    names = [destination.name for destination in destinations]
    if len(set(names)) != len(names):
        raise ConfigError('destinations of one type need different names: add "name"')
    return Config(_times(data.get('times', ['03:00'])), destinations)


def _times(values: object) -> tuple[time, ...]:
    if not isinstance(values, list) or not values:
        raise ConfigError('"times" must be a list like ["03:00"]')
    for value in values:
        if not isinstance(value, str) or not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', value):
            raise ConfigError(f'"times": {value!r} is not a time like "03:00"')
    return tuple(sorted({time.fromisoformat(value) for value in values}))


def _destination(item: dict, folder: Path) -> Destination:
    kind = item.get('type')
    if kind not in BUILDERS:
        raise ConfigError(f'unknown type of a destination: {kind!r}, expected one of {", ".join(BUILDERS)}')
    name = item.get('name', kind)
    keep_days = item.get('keep_days', _default_keep_days())
    if not isinstance(keep_days, int) or isinstance(keep_days, bool) or keep_days < 0:
        raise ConfigError(f'{name}: "keep_days" must be a whole number, 0 to keep everything')
    fields, build = BUILDERS[kind]
    _only(item, COMMON | fields, name)
    return build(item, name, keep_days, folder)


def _default_keep_days() -> int:
    value = os.getenv('BACKUP_KEEP_DAYS') or '7'
    if not value.isdigit():
        raise ConfigError('BACKUP_KEEP_DAYS must be a whole number')
    return int(value)


def _local(item: dict, name: str, keep_days: int, folder: Path) -> LocalFolder:
    path = Path(_text(item, 'path', name, LOCAL_ROOT))
    if path.is_relative_to(EXTRA_ROOT) and not os.getenv('BACKUP_EXTRA_ROOT'):
        raise ConfigError(f'{name}: set BACKUP_EXTRA_ROOT in .env, the folder on this computer for {EXTRA_ROOT}')
    # a folder that is not mounted lives in the container and disappears with it
    if not any(os.path.ismount(part) for part in (path, *path.parents) if part != part.parent):
        raise ConfigError(f'{name}: {path} is not a folder of this computer, use {LOCAL_ROOT} (BACKUP_ROOT in .env) '
                          f'or {EXTRA_ROOT} (BACKUP_EXTRA_ROOT)')
    return LocalFolder(name, keep_days, path)


def _google(item: dict, name: str, keep_days: int, folder: Path) -> Rclone:
    section = {'type': 'drive', 'scope': 'drive'}
    account = _secret(item, 'service_account', name, folder)
    token = _secret(item, 'token', name, folder)
    if bool(account) == bool(token):
        raise ConfigError(f'{name}: give either a service account ("service_account_file" or "service_account") '
                          f'or a personal account ("token_file" or "token")')
    if account:
        section['service_account_credentials'] = account
    else:
        section |= {'token': token, 'client_id': _text(item, 'client_id', name, ''),
                    'client_secret': _text(item, 'client_secret', name, '')}
    section |= {'team_drive': _text(item, 'shared_drive', name, ''),
                'root_folder_id': _text(item, 'folder_id', name, '')}
    return Rclone(name, keep_days, f'gdrive:{_text(item, "folder", name, "db_backup")}', _ini('gdrive', section, name))


def _rclone(item: dict, name: str, keep_days: int, folder: Path) -> Rclone:
    if ('config' in item) == ('config_file' in item):
        raise ConfigError(f'{name}: give either "config_file" with "remote" or "config" with "path"')
    if 'config_file' in item:
        remote = _text(item, 'remote', name)
        if ':' not in remote:
            raise ConfigError(f'{name}: "remote" must look like "<name in the config>:<folder>"')
        return Rclone(name, keep_days, remote, _read(folder, _text(item, 'config_file', name), name))
    section = item['config']
    if not isinstance(section, dict) or not section.get('type'):
        raise ConfigError(f'{name}: "config" must be an object with "type", as a section of rclone.conf')
    return Rclone(name, keep_days, f'inline:{_text(item, "path", name)}', _ini('inline', section, name))


BUILDERS: dict[str, tuple[set[str], Callable[[dict, str, int, Path], Destination]]] = {
    'local': ({'path'}, _local),
    'google': ({'folder', 'folder_id', 'shared_drive', 'service_account', 'service_account_file',
                'token', 'token_file', 'client_id', 'client_secret'}, _google),
    'rclone': ({'remote', 'config_file', 'config', 'path'}, _rclone),
}


def _only(item: dict, allowed: set[str], where: str) -> None:
    # a mistyped setting must not be silently ignored; "_..." is a comment
    if unknown := sorted(key for key in item if key not in allowed and not key.startswith('_')):
        raise ConfigError(f'{where}: unknown setting {", ".join(unknown)}')


def _text(item: dict, key: str, where: str, default: str | None = None) -> str:
    value = item.get(key, default)
    if not isinstance(value, str) or (default is None and not value):
        raise ConfigError(f'{where}: "{key}" is required' if key not in item else f'{where}: "{key}" must be a text')
    return value


def _read(folder: Path, name: str, where: str) -> str:
    try:
        return (folder / name).read_text(encoding='utf-8-sig')
    except (OSError, UnicodeDecodeError) as error:
        raise ConfigError(f'{where}: cannot read config/backup/{name}') from error


def _secret(item: dict, key: str, where: str, folder: Path) -> str:
    """JSON in one line: from the file "<key>_file", or given directly as an object or a text. Empty: not given."""
    if key in item and f'{key}_file' in item:
        raise ConfigError(f'{where}: give either "{key}" or "{key}_file"')
    value = item.get(key)
    if f'{key}_file' in item:
        value = _read(folder, _text(item, f'{key}_file', where), where)
    if not value:
        return ''
    try:
        value = json.loads(value) if isinstance(value, str) else value
    except json.JSONDecodeError as error:
        raise ConfigError(f'{where}: "{key}" is not valid JSON') from error
    if not isinstance(value, dict):
        raise ConfigError(f'{where}: "{key}" must be a JSON object')
    return json.dumps(value)


def _ini(section: str, values: dict, where: str) -> str:
    lines = [f'[{section}]']
    for key, value in values.items():
        if isinstance(value, bool):
            value = str(value).lower()
        value = json.dumps(value) if isinstance(value, dict) else str(value)
        if '\n' in f'{key}{value}' or '\r' in f'{key}{value}':
            raise ConfigError(f'{where}: "{key}" must be one line')
        if value:
            lines.append(f'{key} = {value}')
    return '\n'.join(lines) + '\n'
