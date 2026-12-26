"""The backup container (deploy/backup) without its databases; with them: scripts/backup_test.py."""
import json
import sys
from datetime import datetime, time, timedelta
from pathlib import Path

import pytest
from prometheus_client.parser import text_string_to_metric_families

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'deploy' / 'backup'))

from santa_backup import config, metrics, runs, schedule  # noqa: E402
from santa_backup.destinations import LocalFolder, last_line  # noqa: E402
from santa_backup.errors import BackupError, ConfigError  # noqa: E402
from santa_backup.files import outdated  # noqa: E402
from santa_backup.log import log  # noqa: E402

KEY = {'type': 'service_account', 'private_key': 'line\nline'}


@pytest.fixture(autouse=True)
def environment(monkeypatch):
    monkeypatch.setattr(config.os.path, 'ismount', lambda path: Path(path).as_posix() == '/backups')
    for name in ('BACKUP_KEEP_DAYS', 'BACKUP_EXTRA_ROOT', 'TELEGRAM_TOKEN', 'TELEGRAM_CHAT_ID'):
        monkeypatch.delenv(name, raising=False)


def one(tmp_path, **item):
    return config.parse({'destinations': [item]}, tmp_path).destinations[0]


class TestConfig:
    def test_without_the_file_a_daily_local_backup(self, tmp_path):
        settings = config.load(tmp_path)
        assert settings.times == (time(3),)
        assert [(d.name, d.keep_days, d.path.as_posix()) for d in settings.destinations] == [('local', 7, '/backups')]

    def test_the_example_is_valid_also_with_everything_turned_on(self, tmp_path, monkeypatch):
        monkeypatch.setenv('BACKUP_EXTRA_ROOT', '/mnt/disk')
        monkeypatch.setattr(config.os.path, 'ismount', lambda path: True)
        data = json.loads((ROOT / 'config' / 'backup' / 'backup.example.json').read_text(encoding='utf-8'))
        assert [d.name for d in config.parse(data, tmp_path).destinations] == ['local']
        for item in data['destinations']:
            item['enabled'] = True
        for name in ('google_token.json', 'gdrive_key.json', 'rclone.conf'):
            (tmp_path / name).write_text('{"a": 1}')
        assert len(config.parse(data, tmp_path).destinations) == len(data['destinations'])

    def test_a_key_from_a_file_and_given_directly_are_the_same(self, tmp_path):
        (tmp_path / 'key.json').write_text(json.dumps(KEY, indent=2))
        from_file = one(tmp_path, type='google', shared_drive='ID', service_account_file='key.json')
        assert from_file == one(tmp_path, type='google', shared_drive='ID', service_account=KEY)
        assert from_file == one(tmp_path, type='google', shared_drive='ID', service_account=json.dumps(KEY))
        assert from_file.remote == 'gdrive:db_backup'
        assert 'team_drive = ID\n' in from_file.config
        assert f'service_account_credentials = {json.dumps(KEY)}\n' in from_file.config

    def test_rclone_from_a_file_and_directly(self, tmp_path):
        (tmp_path / 'rclone.conf').write_text('[nas]\ntype = sftp\n')
        from_file = one(tmp_path, type='rclone', config_file='rclone.conf', remote='nas:santa')
        assert (from_file.remote, from_file.config) == ('nas:santa', '[nas]\ntype = sftp\n')
        direct = one(tmp_path, type='rclone', path='santa', config={'type': 'sftp', 'port': 22, 'ask': False})
        assert (direct.remote, direct.config) == ('inline:santa', '[inline]\ntype = sftp\nport = 22\nask = false\n')

    @pytest.mark.parametrize('item, message', [
        ({'type': 'ftp'}, 'unknown type'),
        ({'type': 'local', 'keepdays': 3}, 'unknown setting keepdays'),
        ({'type': 'local', 'keep_days': -1}, 'keep_days'),
        ({'type': 'local', 'keep_days': True}, 'keep_days'),
        ({'type': 'local', 'path': '/srv/lost'}, 'not a folder of this computer'),
        ({'type': 'local', 'path': '/backups_extra'}, 'BACKUP_EXTRA_ROOT'),
        ({'type': 'google'}, 'either a service account'),
        ({'type': 'google', 'token': {'a': 1}, 'service_account': KEY}, 'either a service account'),
        ({'type': 'google', 'token': '{'}, 'not valid JSON'),
        ({'type': 'google', 'token_file': 'absent.json'}, 'cannot read config/backup/absent.json'),
        ({'type': 'rclone'}, 'either "config_file"'),
        ({'type': 'rclone', 'config': {'type': 'sftp'}}, '"path" is required'),
        ({'type': 'rclone', 'config': {'type': 'sftp', 'host': 'a\nb'}, 'path': 'x'}, 'one line'),
        ({'type': 'local', 'enabled': False}, 'no destination'),
    ])
    def test_mistakes_are_named(self, tmp_path, item, message):
        with pytest.raises(ConfigError, match=message):
            one(tmp_path, **item)

    @pytest.mark.parametrize('data', [[], {'times': '03:00'}, {'times': ['24:00']}, {'times': []}, {'time': ['03:00']},
                                      {'destinations': [{'type': 'local'}, {'type': 'local'}]}])
    def test_mistakes_of_the_whole_file(self, tmp_path, data):
        with pytest.raises(ConfigError):
            config.parse(data, tmp_path)

    def test_no_secret_in_the_message(self, tmp_path):
        with pytest.raises(ConfigError) as error:
            one(tmp_path, type='google', token='{"refresh_token": "SECRET"')
        assert 'SECRET' not in str(error.value)


def test_only_old_backups_are_outdated():
    now = datetime(2026, 12, 26, 3)
    names = ['postgres/db_backup_20261218_030000.sql.gz', 'postgres/db_backup_20261219_030000.sql.gz',
             'redis/redis_20200101_003000.rdb.gz', 'postgres/notes.txt', 'db_backup_20200101_000000.sql.gz']
    assert outdated(names, 7, now) == [names[0], names[2]]
    assert outdated(names, 0, now) == []


def test_the_reason_of_rclone_is_not_lost_behind_a_long_address():
    text = f'2026/12/26 14:51:39 NOTICE: Failed: Get "https://www.googleapis.com/files?{"x" * 900}": invalid_grant'
    assert last_line(text) == 'Failed: Get "https://www.googleapis.com/files": invalid_grant'


class TestRuns:
    @pytest.fixture
    def dumps(self, monkeypatch):
        dumps = {'postgres': lambda path: path.write_bytes(b'pg'), 'redis': lambda path: path.write_bytes(b'rd')}
        monkeypatch.setattr(runs, 'DUMPS', dumps)
        return dumps

    def test_a_failed_dump_does_not_stop_the_other_and_keeps_the_old_copies(self, tmp_path, dumps):
        def fail(path):
            raise BackupError('no connection')

        dumps['postgres'] = fail
        folder = LocalFolder('local', 7, tmp_path)
        (tmp_path / 'postgres').mkdir()
        old = tmp_path / 'postgres' / 'db_backup_20200101_000000.sql.gz'
        old.write_bytes(b'the last good one')
        assert runs.back_up([folder]) == {'postgres': 'no connection'}
        assert old.exists()
        assert len(list((tmp_path / 'redis').iterdir())) == 1

    def test_latest_is_the_newest_with_both_databases(self, tmp_path, monkeypatch):
        folder = LocalFolder('local', 7, tmp_path)
        for name in ('postgres/db_backup_20261225_030000.sql.gz', 'redis/redis_20261225_030000.rdb.gz',
                     'postgres/db_backup_20261226_030000.sql.gz'):
            (tmp_path / name).parent.mkdir(exist_ok=True)
            (tmp_path / name).write_bytes(b'x')
        restored = []
        monkeypatch.setattr(runs, 'restore_postgres', lambda path: restored.append(path.name))
        monkeypatch.setattr(runs, 'restore_redis', lambda path: restored.append(path.name) or 1)
        runs.restore(folder, 'latest', runs.DATABASES)
        assert restored == ['db_backup_20261225_030000.sql.gz', 'redis_20261225_030000.rdb.gz']
        runs.restore(folder, 'latest', ['postgres'])
        assert restored[2:] == ['db_backup_20261226_030000.sql.gz']
        with pytest.raises(BackupError, match='no redis/redis_20261226_030000.rdb.gz'):
            runs.restore(folder, '20261226_030000', runs.DATABASES)
        assert len(restored) == 3


class TestSchedule:
    NOW = datetime(2026, 12, 26, 12)

    @pytest.fixture
    def world(self, tmp_path, monkeypatch):
        class World:
            runs, alerts, errors = [], [], {}
            settings = config.Config((time(3), time(15)), (LocalFolder('a', 7, tmp_path), LocalFolder('b', 7, tmp_path)))

            def run(self, destinations):
                self.runs.append([d.name for d in destinations])
                return dict(self.errors)

            def scheduler(self):
                return schedule.Scheduler(self.run, tmp_path / 'done', tmp_path / 'health')

        world = World()
        world.runs, world.alerts = [], []
        monkeypatch.setattr(config, 'load', lambda: world.settings)
        monkeypatch.setattr(schedule, 'alert', world.alerts.append)
        return world

    def test_the_last_moment_of_the_schedule(self):
        times = (time(3), time(15))
        assert schedule.last_due(self.NOW, times) == datetime(2026, 12, 26, 3)
        assert schedule.last_due(datetime(2026, 12, 26, 15), times) == datetime(2026, 12, 26, 15)
        assert schedule.last_due(datetime(2026, 12, 26, 2), times) == datetime(2026, 12, 25, 15)

    def test_a_missed_backup_is_made_once_also_after_a_restart(self, world):
        scheduler = world.scheduler()
        scheduler.step(self.NOW)
        scheduler.step(self.NOW + timedelta(minutes=1))
        world.scheduler().step(self.NOW + timedelta(minutes=2))
        assert len(world.runs) == 1
        scheduler.step(datetime(2026, 12, 26, 15))
        assert len(world.runs) == 2

    def test_only_what_failed_is_repeated_every_hour_with_one_alert(self, world):
        scheduler = world.scheduler()
        world.errors = {'b': 'no connection'}
        scheduler.step(self.NOW)
        scheduler.step(self.NOW + timedelta(minutes=59))
        scheduler.step(self.NOW + timedelta(minutes=60))
        assert world.runs == [['a', 'b'], ['b']]
        assert world.alerts == ['b: no connection']
        assert scheduler.health_file.read_text() == 'b: no connection'
        world.errors = {}
        scheduler.step(self.NOW + timedelta(minutes=121))
        scheduler.step(self.NOW + timedelta(minutes=179))
        assert world.runs[2:] == [['b']]
        assert scheduler.health_file.read_text() == ''

    def test_a_failed_dump_is_repeated_for_every_destination(self, world):
        scheduler = world.scheduler()
        world.errors = {'postgres': 'no connection'}
        scheduler.step(self.NOW)
        scheduler.step(self.NOW + timedelta(hours=1))
        assert world.runs == [['a', 'b'], ['a', 'b']]

    def test_a_mistake_in_the_config_is_reported_once_and_recovers(self, world, monkeypatch):
        def broken():
            raise ConfigError('bad')

        scheduler = world.scheduler()
        with monkeypatch.context() as patch:
            patch.setattr(config, 'load', broken)
            scheduler.step(self.NOW)
            scheduler.step(self.NOW)
        assert (world.runs, world.alerts) == ([], ['bad'])
        assert scheduler.health_file.read_text() == 'bad'
        scheduler.step(self.NOW)
        assert len(world.runs) == 1
        assert scheduler.health_file.read_text() == ''


def test_the_metrics_of_the_backups(tmp_path):
    done = tmp_path / 'done'
    names = ['config', 'postgres', 'my "nas"']

    def read(failed):
        families = text_string_to_metric_families(metrics.render(failed, names, done))
        return {(sample.name, *sample.labels.values()): sample.value for family in families for sample in family.samples}

    assert read(set())['santa_backup_last_success_timestamp_seconds',] == 0
    done.write_text('')
    values = read({'my "nas"'})
    assert values['santa_backup_last_success_timestamp_seconds',] == done.stat().st_mtime
    assert (values['santa_backup_failed', 'my "nas"'], values['santa_backup_failed', 'postgres']) == (1, 0)


def test_the_log_is_json_by_default(capsys, monkeypatch):
    monkeypatch.delenv('LOG_FORMAT', raising=False)
    log('copied "x"', 'ERROR')
    entry = json.loads(capsys.readouterr().out)
    assert (entry['level'], entry['logger'], entry['message']) == ('ERROR', 'backup', 'copied "x"')
    monkeypatch.setenv('LOG_FORMAT', 'text')
    log('copied')
    assert capsys.readouterr().out.rstrip().endswith('INFO     copied')
