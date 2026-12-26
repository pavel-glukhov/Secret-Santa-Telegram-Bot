"""The setup page (docs/setup/index.html): the files it makes are the ones the bot and the backups read."""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from dotenv import dotenv_values

from app.core.encryption import CryptData

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'deploy' / 'backup'))
from santa_backup import config as backup_config  # noqa: E402

PAGE = (ROOT / 'docs' / 'setup' / 'index.html').read_text(encoding='utf-8')
EXAMPLE = (ROOT / '.env.example').read_text(encoding='utf-8')
TOKEN = '123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw0'
FILLED = {'TELEGRAM_TOKEN': TOKEN, 'TELEGRAM_LOGIN': 'my_santa_bot', 'SUPPORT_ACCOUNT': 'helper'}
WEBHOOK = {'DOMAIN_NAME': 'santa.example.com', 'EMAIL': 'me@example.com'}

NODE = shutil.which('node')
needs_node = pytest.mark.skipif(NODE is None, reason='Node.js runs the script of the page')


def _script(name: str) -> str:
    return re.search(rf'<script id="{name}">(.*?)</script>', PAGE, re.DOTALL)[1]


def run(code: str, **values):
    """The result of a JavaScript function body that sees Setup, TEXTS, TEMPLATE and the values."""
    given = {'TEMPLATE': EXAMPLE, **values}
    source = '\n'.join([
        _script('texts'), _script('logic'),
        *(f'const {name} = {json.dumps(value)};' for name, value in given.items()),
        "const filled = (env = {}) => { const s = Setup.newState(TEMPLATE, 'Asia/Almaty');"
        " Object.assign(s.env, env); return s; };",
        f'console.log(JSON.stringify((() => {{ {code} }})() ?? null));'])
    done = subprocess.run([NODE, '-'], input=source, capture_output=True, text=True, encoding='utf-8', timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def read_env(tmp_path, text: str) -> dict[str, str]:
    path = tmp_path / 'made.env'
    path.write_text(text, encoding='utf-8')
    return dotenv_values(path, interpolate=False)


# --- the page itself --------------------------------------------------------


def test_nothing_can_leave_the_page():
    policy = re.search(r'Content-Security-Policy" content="([^"]+)"', PAGE)[1]
    assert "default-src 'none'" in policy and "form-action 'none'" in policy and 'connect-src' not in policy
    assert not re.search(r'<script[^>]+src=|<link|<iframe|<img|fetch\(|XMLHttpRequest|sendBeacon|innerHTML', PAGE)


def test_the_page_is_up_to_date():
    done = subprocess.run([sys.executable, 'scripts/setup_page.py', '--check'], cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout


@needs_node
def test_both_languages_have_the_same_texts():
    names = run('''const names = (node, path = "") => Object.entries(node).flatMap(([key, value]) =>
        typeof value === "string" || Array.isArray(value) ? [path + key] : names(value, `${path}${key}.`));
        return [names(TEXTS.ru), names(TEXTS.eng)];''')
    assert names[0] == names[1]
    used = set(re.findall(r'data-t="(\w+)"', PAGE))
    assert used <= set(names[0])


@needs_node
def test_every_command_and_check_has_its_texts():
    missing = run('''const absent = [];
        for (const os of ["windows", "linux"]) for (const mode of ["polling", "webhook"])
        for (const copy of ["none", "google"]) for (const old of [false, true]) for (const id of ["", "1"]) {
            const s = filled({TELEGRAM_CHAT_ID: id}); s.os = os; s.copy = copy;
            if (old) Setup.importEnv(s, "TELEGRAM_TOKEN=1:a");
            Setup.setMode(s, mode);
            const keys = Setup.commands(s).flatMap((c) => [c.title, ...c.notes])
                .concat(Setup.checks(s).flatMap((c) => [c.id, ...c.notes, ...(c.failed ? [c.failed.note] : [])]));
            absent.push(...keys.filter((key) => !TEXTS.ru[key]));
        }
        return absent;''')
    assert missing == []


# --- .env -------------------------------------------------------------------


@needs_node
@pytest.mark.parametrize('mode, compose', [('polling', 'docker-compose_long_polling.yaml'),
                                           ('webhook', 'docker-compose.yaml')])
def test_the_env_file_is_complete(tmp_path, mode, compose):
    text, problems = run('''const s = filled(VALUES); Setup.setMode(s, MODE);
        return [Setup.buildEnv(TEMPLATE, s.env), Setup.problems(s)];''', VALUES=FILLED | WEBHOOK, MODE=mode)
    assert problems == []
    env = read_env(tmp_path, text)
    assert env['COMPOSE_FILE'] == compose and (ROOT / compose).exists()
    assert {name: env[name] for name in FILLED} == FILLED
    assert env['SERVER_TIMEZONE'] == 'Asia/Almaty' and env['ROOM_NUMBER_LENGTH'] == '6'
    crypt = CryptData(key=env['ENCRYPT_SECRET_KEY'])
    assert crypt.decrypt_text(crypt.encrypt('Address')) == 'Address'
    for name in ('DATABASE_PASSWORD', 'REDIS_PASSWORD', 'WEBHOOK_SECRET'):
        assert re.fullmatch(r'[A-Za-z0-9]{32}', env[name])
    assert len({env[name] for name in ('DATABASE_PASSWORD', 'REDIS_PASSWORD', 'WEBHOOK_SECRET')}) == 3
    # the comments and the order of the example stay
    assert [line for line in text.splitlines() if line.startswith('# ')] == \
        [line for line in EXAMPLE.splitlines() if line.startswith('# ')]


@needs_node
def test_samples_of_the_example_are_not_taken_for_values(tmp_path):
    env = read_env(tmp_path, run('return Setup.buildEnv(TEMPLATE, filled().env);'))
    assert [env[name] for name in ('TELEGRAM_LOGIN', 'SUPPORT_ACCOUNT', 'TELEGRAM_CHAT_ID', 'DOMAIN_NAME', 'EMAIL')] \
        == [''] * 5


@needs_node
def test_every_page_makes_its_own_secrets():
    keys = run('return [1, 2, 3].map(() => filled().env).flatMap((e) => [e.ENCRYPT_SECRET_KEY, e.REDIS_PASSWORD]);')
    assert len(set(keys)) == 6


@needs_node
def test_a_path_with_spaces_is_read_back(tmp_path):
    text = run('''return Setup.buildEnv(TEMPLATE,
        filled({BACKUP_ROOT: Setup.clean("BACKUP_ROOT", "D:\\\\Мои копии\\\\santa # 1")}).env);''')
    assert read_env(tmp_path, text)['BACKUP_ROOT'] == 'D:/Мои копии/santa # 1'


# --- an .env that exists ----------------------------------------------------

OLD = '''\ufeffENCRYPT_SECRET_KEY=MDEyMzQ1Njc4OTAxMjM0NTY3ODkwMTIzNDU2Nzg5MDE=
TELEGRAM_TOKEN=123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw0
TELEGRAM_LOGIN=old_bot
SUPPORT_ACCOUNT="helper"
DATABASE_NAME=game
DATABASE_USER=owner
DATABASE_PASSWORD='it"s $ecret'
REDIS_PASSWORD=p@ss#word
ROOM_NUMBER_LENGTH=7 # longer
REDIS_POLICY=allkeys-lru
COMPOSE_FILE=docker-compose_long_polling.yaml
'''


@needs_node
def test_a_bot_that_has_run_keeps_its_secrets(tmp_path):
    result, text, problems, titles = run('''const s = filled(); const result = Setup.importEnv(s, OLD);
        return [result, Setup.buildEnv(TEMPLATE, s.env, s.imported), Setup.problems(s),
                Setup.commands(s).map((c) => c.title)];''', OLD=OLD.replace('\n', '\r\n'))
    before = read_env(tmp_path, OLD.lstrip('\ufeff'))
    after = read_env(tmp_path, text)
    assert {name: after[name] for name in before if name != 'REDIS_POLICY'} == \
        {name: value for name, value in before.items() if name != 'REDIS_POLICY'}
    assert result == {'count': 10, 'dropped': ['REDIS_POLICY'], 'noKey': False}
    assert after['WEBHOOK_SECRET'] == '' and 'REDIS_POLICY' not in text
    assert problems == []
    assert 'c_clone' not in titles and 'c_folder' in titles


@needs_node
def test_a_former_env_without_the_key_is_pointed_out():
    assert run('return Setup.importEnv(filled(), "TELEGRAM_LOGIN=old_bot").noKey;') is True
    assert run('const s = filled(); return [Setup.importEnv(s, "hello"), Setup.isImported(s)];') == [{'count': 0}, False]


# --- checks of the fields ---------------------------------------------------


@needs_node
def test_the_fields_that_are_left(tmp_path):
    left = run('''const s = filled(); const polling = Setup.problems(s); Setup.setMode(s, "webhook");
        s.copy = "google"; return [polling, Setup.problems(s)];''')
    assert left[0] == list(FILLED) or set(left[0]) == set(FILLED)
    assert set(left[1]) == {*FILLED, *WEBHOOK, 'google_token'}


@needs_node
@pytest.mark.parametrize('name, good, bad', [
    ('TELEGRAM_TOKEN', [TOKEN], ['123456789', 'my_bot', TOKEN + ' x']),
    ('TELEGRAM_LOGIN', ['my_santa_bot', '@my_santa_bot', 'https://t.me/my_santa_bot'], ['my bot', 'бот']),
    ('TELEGRAM_CHAT_ID', ['', '999999999'], ['@name', '12a']),
    ('DOMAIN_NAME', ['santa.example.com', 'https://Santa.Example.com/admin', 'xn--80aswg.xn--p1ai'],
     ['localhost', '10.0.0.1', 'a b.com', '']),
    ('EMAIL', ['me@example.com'], ['me', 'me@example']),
    ('BACKUP_ROOT', ['./backups', '/var/backups/santa'], ['', 'backups', '~/backups', "/it's", '/a$b', 'D:/backups']),
    ('BACKUP_KEEP_DAYS', ['0', '30'], ['', '-1', 'a']),
    ('ROOM_NUMBER_LENGTH', ['5', '8'], ['4', '9', '']),
    ('SERVER_TIMEZONE', ['Asia/Almaty', 'UTC'], ['Almaty', 'GMT+5 hours']),
    ('ENCRYPT_SECRET_KEY', ['MDEyMzQ1Njc4OTAxMjM0NTY3ODkwMTIzNDU2Nzg5MDE='], ['', 'secret']),
    ('WEBHOOK_SECRET', ['', 'a-b_1'], ['a b', 'я' * 5]),
])
def test_a_field(name, good, bad):
    errors = run('''return VALUES.map((value) => { const s = filled(); Setup.setMode(s, "webhook");
        s.env[NAME] = Setup.clean(NAME, value); return Setup.check(s, NAME); });''', NAME=name, VALUES=good + bad)
    assert errors[:len(good)] == [''] * len(good)
    assert all(errors[len(good):]), dict(zip(bad, errors[len(good):], strict=True))


@needs_node
def test_a_windows_path_needs_the_drive():
    code = '''return ["D:\\\\backups\\\\santa", "./backups", "/var/backups"].map((path) => { const s = filled();
        s.os = "windows"; s.env.BACKUP_ROOT = Setup.clean("BACKUP_ROOT", path); return Setup.check(s, "BACKUP_ROOT"); });'''
    assert run(code) == ['', '', 'path_windows']


# --- backup.json ------------------------------------------------------------

RCLONE_SAYS = 'Paste the following into your remote machine --->\n{"access_token":"a","refresh_token":"r"}\n<---End paste'


@needs_node
def test_without_another_place_there_is_no_backup_json():
    assert run('return Setup.buildBackup(filled());') is None


@needs_node
@pytest.mark.parametrize('copy, extra', [
    ('google', {'client_id': 'id.apps', 'client_secret': 'secret', 'google_token': RCLONE_SAYS}),
    ('google', {'google_token': RCLONE_SAYS}),
    ('workspace', {'shared_drive': '0ABC'}),
    ('rclone', {'remote': 'nas:backups/santa'}),
])
def test_the_backup_container_reads_backup_json(tmp_path, copy, extra):
    text, problems = run('''const s = filled(VALUES); s.copy = COPY; Object.assign(s.extra, EXTRA);
        return [Setup.buildBackup(s), Setup.problems(s)];''', VALUES=FILLED, COPY=copy, EXTRA=extra)
    assert problems == []
    (tmp_path / 'gdrive_key.json').write_text('{"type": "service_account", "private_key": "x"}')
    (tmp_path / 'rclone.conf').write_text('[nas]\ntype = sftp\n')
    data = json.loads(text)
    local, other = data['destinations']
    assert local == {'type': 'local'}
    # the folder of the computer is mounted in the container only
    (destination,) = backup_config.parse(data | {'destinations': [other]}, tmp_path).destinations
    if copy == 'google':
        assert '"refresh_token": "r"' in destination.config or '"refresh_token":"r"' in destination.config


@needs_node
def test_commands_of_the_page_exist():
    """What the page tells to run is known to the project."""
    text = run('''return ["windows", "linux"].flatMap((os) => { const s = filled(VALUES); s.os = os; s.copy = "rclone";
        Setup.setMode(s, "webhook");
        return [...Setup.commands(s), ...Setup.checks(s)].flatMap((c) => [...c.lines, ...(c.failed?.lines ?? [])]); })
        .join("\\n");''', VALUES=FILLED | WEBHOOK)
    services = set(re.findall(r'docker compose (?:exec|logs) (\w+)', text))
    compose = (ROOT / 'docker-compose.yaml').read_text(encoding='utf-8')
    assert services and all(f'\n  {service}:' in compose for service in services)
    assert 'Move-Item -Force "$HOME\\Downloads\\santa.env" .env' in text
    assert 'mv ~/Downloads/backup.json config/backup/backup.json' in text
