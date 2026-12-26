"""The same format as the bot has, app/core/logs.py: JSON, or plain text with LOG_FORMAT=text."""
import json
import os
import sys
from datetime import datetime


def log(text: str, level: str = 'INFO') -> None:
    moment = datetime.now().astimezone().isoformat(timespec='milliseconds')
    # a command by hand: a person reads it
    if sys.stdout.isatty() or (os.getenv('LOG_FORMAT') or 'json').lower() == 'text':
        print(f'{moment} {level:<8} {text}', flush=True)
    else:
        print(json.dumps({'timestamp': moment, 'level': level, 'logger': 'backup', 'message': text},
                         ensure_ascii=False), flush=True)
