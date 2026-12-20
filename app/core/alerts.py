"""
CRITICAL log records are sent to the administrator chat (TELEGRAM_CHAT_ID)
through the Bot API, so that a bot that cannot start or stops working is
noticed without reading the logs.

The handler uses plain HTTP, not aiogram: it must work while the bot is
not initialized. A failure to deliver an alert is written to stderr and
never raises. The same message is sent at most once per THROTTLE_SECONDS:
with "restart: always" a bot that cannot start would otherwise repeat the
alert at every restart. The throttle marks are files in the temporary
directory, which survives a restart of the container.
"""
import hashlib
import logging
import os
import sys
import tempfile
import time
import urllib.parse
import urllib.request

THROTTLE_SECONDS = 3600
TIMEOUT_SECONDS = 5
TELEGRAM_TEXT_LIMIT = 4096


class TelegramAlertHandler(logging.Handler):
    def __init__(self, token: str, chat_id: str,
                 throttle_dir: str | None = None,
                 throttle_seconds: int = THROTTLE_SECONDS,
                 level: int = logging.CRITICAL,
                 test_server: bool = False,
                 api_server: str | None = None):
        super().__init__(level=level)
        self.token = token
        # the test environment has its own path; another Bot API server its own address
        self.api_url = f'{api_server or "https://api.telegram.org"}/bot{token}' + ('/test' if test_server else '')
        self.chat_id = chat_id
        self.throttle_dir = throttle_dir or tempfile.gettempdir()
        self.throttle_seconds = throttle_seconds

    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = record.getMessage()
            mark = os.path.join(self.throttle_dir,
                                'santa_alert_' + hashlib.sha256(message.encode()).hexdigest()[:16])
            if os.path.exists(mark) and time.time() - os.path.getmtime(mark) < self.throttle_seconds:
                return
            text = f'🚨 Secret Santa bot, {record.levelname} in {record.name}:\n\n{message}'
            self._send(text[:TELEGRAM_TEXT_LIMIT])
            with open(mark, 'w'):
                pass
        except Exception as e:
            sys.stderr.write(f'The alert could not be sent to Telegram: {type(e).__name__}\n')

    def _send(self, text: str) -> None:
        data = urllib.parse.urlencode({'chat_id': self.chat_id, 'text': text}).encode()
        request = urllib.request.Request(f'{self.api_url}/sendMessage', data=data)
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            response.read()


def install_alert_handler(token: str | None, chat_id: str | None,
                          logger: logging.Logger | None = None,
                          test_server: bool = False,
                          api_server: str | None = None) -> TelegramAlertHandler | None:
    """Attach the handler to logger (the root logger); without a chat id alerts are off."""
    logger = logger or logging.getLogger()
    for handler in [h for h in logger.handlers if isinstance(h, TelegramAlertHandler)]:
        logger.removeHandler(handler)
    if not token or not chat_id:
        return None
    handler = TelegramAlertHandler(token, chat_id, test_server=test_server, api_server=api_server)
    logger.addHandler(handler)
    return handler
