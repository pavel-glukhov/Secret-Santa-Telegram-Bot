"""What the documentation and the examples say must be what the code does."""
import re
from pathlib import Path

import pytest
from prometheus_client import REGISTRY

from app.core import metrics  # noqa: F401  registers the metrics
from app.core.config.app_config import load_config

ROOT = Path(__file__).resolve().parents[2]
SETTINGS = ('docs/settings.md', 'docs/settings.ru.md')
ADMIN = ('docs/admin.md', 'docs/admin.ru.md')
PAGES = sorted(path.relative_to(ROOT).as_posix() for path in [*ROOT.glob('*.md'), *(ROOT / 'docs').glob('*.md')])
CADDYFILE = 'deploy/caddy/Caddyfile'
# set by Docker Compose for the containers, not by the user
INTERNAL = {'TZ'}


def _read(name: str) -> str:
    return (ROOT / name).read_text(encoding='utf-8')


def _documented(page: str) -> dict[str, str]:
    """Variable -> its default, from the table of the settings."""
    rows = re.findall(r'^\|[^|]*\| `([A-Z_]+)` \|[^|]*\|([^|]*)\|', _read(page), re.MULTILINE)
    return {name: default.strip().strip('`') for name, default in rows}


def _used() -> set[str]:
    names = set()
    for path in [*(ROOT / 'app').rglob('*.py'), ROOT / 'manage.py', *(ROOT / 'deploy').rglob('*.py')]:
        names |= set(re.findall(r"""(?:getenv\(|environ\[|environ\.get\(|_is_on\()['"]([A-Z_]+)['"]""",
                                path.read_text(encoding='utf-8')))
    for path in ROOT.glob('docker-compose*.yaml'):
        names |= set(re.findall(r'\$\{([A-Z_]+)', path.read_text(encoding='utf-8')))
    names |= set(re.findall(r'\{\$([A-Z_]+)', _read(CADDYFILE)))
    return names - INTERNAL


@pytest.mark.parametrize('page', SETTINGS)
def test_every_variable_is_in_the_settings(page):
    documented = set(_documented(page))
    assert _used() - documented == set()
    # COMPOSE_FILE is read by Docker Compose itself
    assert documented - _used() == {'COMPOSE_FILE'}


def test_every_variable_is_in_the_example():
    example = set(re.findall(r'^#?([A-Z_]+)=', _read('.env.example'), re.MULTILINE))
    assert example == set(_documented(SETTINGS[0]))


def test_both_languages_name_the_same_defaults():
    def values(page):
        return {name: default for name, default in _documented(page).items() if re.fullmatch(r'[\w./-]+', default)}
    assert values(SETTINGS[0]) == values(SETTINGS[1])


def test_the_documented_defaults_are_the_real_ones(monkeypatch):
    documented = _documented(SETTINGS[0])
    for name in documented:
        monkeypatch.delenv(name, raising=False)
    config = load_config.__wrapped__()
    real = {
        'ROOM_NUMBER_LENGTH': config.room.room_number_length, 'USER_ROOMS_LIMIT': config.room.user_rooms_count,
        'DATABASE_HOST': config.db.host, 'DATABASE_PORT': config.db.port,
        'POOL_SIZE': config.db.pool_size, 'MAX_OVERFLOW': config.db.max_overflow,
        'REDIS_HOST': config.redis.host, 'REDIS_PORT': config.redis.port, 'REDIS_DB': config.redis.db,
        'LOG_LEVEL': config.log.level, 'LOG_FORMAT': config.log.format,
        'METRICS_ENABLED': str(config.metrics.enabled).lower(), 'METRICS_PORT': config.metrics.port,
        'TELEGRAM_TEST_SERVER': str(config.bot.test_server).lower(),
    }
    assert {name: str(value) for name, value in real.items()} == {name: documented[name] for name in real}


def _bot_metrics() -> dict[str, tuple]:
    collectors = set(REGISTRY._names_to_collectors.values())
    return {c._name: c._labelnames for c in collectors if getattr(c, '_name', '').startswith('santa_')}


@pytest.mark.parametrize('page', ADMIN)
def test_every_metric_is_in_the_documentation(page):
    text = _read(page)
    missing = [name for name in _bot_metrics() if name not in text and name != 'santa_info']
    assert missing == []


def test_labels_are_not_taken_by_prometheus():
    # Prometheus sets job and instance itself; a label of ours with such a name becomes exported_job
    assert [name for name, labels in _bot_metrics().items() if {'job', 'instance'} & set(labels)] == []


def test_alerts_use_metrics_that_exist():
    used = set(re.findall(r'santa_\w+', _read('deploy/monitoring/alerts.yml')))
    known = set(_bot_metrics()) | {'santa_backup_failed', 'santa_backup_last_success_timestamp_seconds'}
    assert {name.removesuffix('_total') for name in used} <= known


def _anchors(text: str) -> set[str]:
    """The anchors GitHub gives to the headings."""
    headings = re.findall(r'^#+ (.+)$', text, re.MULTILINE)
    return {re.sub(r'[^\w\- ]', '', heading.lower()).replace(' ', '-') for heading in headings}


@pytest.mark.parametrize('page', PAGES)
def test_links_between_the_pages_lead_somewhere(page):
    for target, anchor in re.findall(r'\]\((?!https?:)([^)#]*)(?:#([^)]+))?\)', _read(page)):
        path = (ROOT / page).parent / target if target else ROOT / page
        assert path.exists(), target
        assert not anchor or anchor in _anchors(path.read_text(encoding='utf-8')), f'{target}#{anchor}'
