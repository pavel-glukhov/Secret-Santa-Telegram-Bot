"""The logs: every line is JSON, says what it belongs to, and never shows the token."""
import json
import logging
import logging.config
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from app.core import logs
from app.core.config import app_config
from app.core.config.app_config import load_config, setup_logging

ROOT = Path(__file__).resolve().parents[2]
TOKEN = '123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw0'


@pytest.fixture
def configured(monkeypatch):
    """setup_logging for the test; the handlers of pytest and the levels come back after it."""
    monkeypatch.setattr(app_config, 'install_alert_handler', lambda *args, **kwargs: None)
    root = logging.getLogger()
    handlers, level, app_level = root.handlers[:], root.level, logging.getLogger('app').level

    def configure(**settings):
        config = load_config()
        setup_logging(replace(config, log=replace(config.log, **settings)))

    logs.new_context()
    yield configure
    logs.new_context()
    logging.captureWarnings(False)
    root.handlers[:] = handlers
    root.setLevel(level)
    logging.getLogger('app').setLevel(app_level)


def lines(capsys):
    return [json.loads(line) for line in capsys.readouterr().out.splitlines()]


def test_quotes_and_tracebacks_stay_valid_json(configured, capsys):
    configured()
    log = logging.getLogger('app.test')
    log.warning('Bad Request: can\'t parse "x"\nsecond line')
    try:
        raise ValueError('Привет "мир"')
    except ValueError:
        log.exception('It failed')
    first, second = lines(capsys)
    assert first['message'] == 'Bad Request: can\'t parse "x"\nsecond line'
    assert (first['level'], first['logger']) == ('WARNING', 'app.test')
    assert second['message'] == 'It failed'
    assert 'Traceback' in second['exception'] and 'Привет "мир"' in second['exception']


def test_the_libraries_use_the_same_format_and_nothing_is_written_twice(configured, capsys):
    configured()
    for name in ('app.test', 'aiogram.event', 'apscheduler.executors.default', 'uvicorn.error', 'some.library'):
        logging.getLogger(name).error('once')
    assert [entry['logger'] for entry in lines(capsys)] == [
        'app.test', 'aiogram.event', 'apscheduler.executors.default', 'uvicorn.error', 'some.library']


def test_the_access_log_with_the_token_in_the_address_is_off(configured, capsys):
    configured(level='DEBUG')
    logging.getLogger('uvicorn.access').info(f'"POST /bot/{TOKEN} HTTP/1.1" 200')
    assert lines(capsys) == []


@pytest.mark.parametrize('log_format', ['json', 'text'])
def test_the_token_is_hidden_everywhere(configured, capsys, log_format):
    configured(format=log_format)
    try:
        raise OSError(f'https://api.telegram.org/bot{TOKEN}/getMe')
    except OSError:
        logging.getLogger('app.test').exception(f'No answer from /bot{TOKEN}/')
    output = capsys.readouterr().out
    assert TOKEN not in output
    assert output.count('<token>') >= 2


def test_a_record_says_what_it_belongs_to(configured, capsys):
    configured()
    logs.new_context(update_id=1, user_id=None)
    logs.add_context(room=77)
    logging.getLogger('app.test').info('in a room')
    logs.new_context(update_id=2)
    logging.getLogger('app.test').info('next')
    first, second = lines(capsys)
    assert (first['update_id'], first['room'], 'user_id' in first) == (1, 77, False)
    assert second['update_id'] == 2 and 'room' not in second


def test_text_format_and_level(configured, capsys):
    configured(format='text', level='DEBUG')
    logs.new_context(update_id=5)
    logging.getLogger('app.test').debug('details')
    assert capsys.readouterr().out.rstrip().endswith('DEBUG    app.test: details [update_id=5]')


def test_a_mistake_in_the_settings_is_told_and_the_bot_starts(configured, capsys):
    configured(format='xml', level='LOUD')
    assert [entry['message'] for entry in lines(capsys)] == [
        'LOG_LEVEL "LOUD" is unknown, the default is used', 'LOG_FORMAT "xml" is unknown, the default is used']


@pytest.mark.parametrize('name', ['docker-compose.yaml', 'docker-compose.base.yaml'])
def test_the_logs_of_every_container_are_limited(name):
    services = yaml.safe_load((ROOT / name).read_text(encoding='utf-8'))['services']
    unlimited = [service for service, settings in services.items()
                 if 'extends' not in settings and not settings.get('logging', {}).get('options', {}).get('max-size')]
    assert unlimited == []
