import os
import urllib.parse
import urllib.request

from santa_backup.log import log

TEXT_LIMIT = 4000


def alert(text: str) -> None:
    """A message to the administrator, as the alerts of the bot (app/core/alerts.py)."""
    token, chat_id = os.getenv('TELEGRAM_TOKEN'), os.getenv('TELEGRAM_CHAT_ID')
    if not token or not chat_id:
        return
    server = (os.getenv('TELEGRAM_API_SERVER') or 'https://api.telegram.org').rstrip('/')
    test = '/test' if os.getenv('TELEGRAM_TEST_SERVER', '').lower() in ('1', 'true', 'yes') else ''
    data = urllib.parse.urlencode({'chat_id': chat_id, 'text': f'❌ Secret Santa backup: {text}'[:TEXT_LIMIT]}).encode()
    try:
        with urllib.request.urlopen(f'{server}/bot{token}{test}/sendMessage', data=data, timeout=15) as response:
            response.read()
    except (OSError, ValueError) as error:
        # the text of the error may hold the address with the token
        log(f'The alert was not sent to Telegram: {type(error).__name__}', 'WARNING')
