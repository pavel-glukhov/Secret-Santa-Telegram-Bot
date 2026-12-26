"""
The format of the logs: one line of JSON for a record (LOG_FORMAT=text: plain text), see logging.yaml.

What a record belongs to (the update and its user, the room of a draw) is added to every record written meanwhile,
also by the libraries: add_context().
"""
import json
import logging
import re
from contextvars import ContextVar
from datetime import datetime

_context: ContextVar[dict | None] = ContextVar('log_context', default=None)

# <bot id>:<35 characters>: errors of the connection may quote an address with the token
_TOKEN = re.compile(r'\d{6,}:[A-Za-z0-9_-]{30,}')


def context() -> dict:
    return _context.get() or {}


def add_context(**values) -> None:
    """
    Lasts until the end of the current asyncio task: every update and every job runs in a task of its own.
    Not taken back at the end of an update, so that the error handler of aiogram, outside of the middlewares, has it.
    """
    _context.set({**context(), **{key: value for key, value in values.items() if value is not None}})


def new_context(**values) -> None:
    _context.set({})
    add_context(**values)


def hide_token(text: str) -> str:
    return _TOKEN.sub('<token>', text)


class _Formatter(logging.Formatter):
    @staticmethod
    def moment(record: logging.LogRecord) -> str:
        return datetime.fromtimestamp(record.created).astimezone().isoformat(timespec='milliseconds')

    def details(self, record: logging.LogRecord) -> str:
        parts = []
        if record.exc_info and record.exc_info[0]:
            parts.append(self.formatException(record.exc_info))
        if record.stack_info:
            parts.append(self.formatStack(record.stack_info))
        return '\n'.join(parts)


class JsonFormatter(_Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            'timestamp': self.moment(record),
            'level': record.levelname,
            'logger': record.name,
            'message': record.getMessage(),
            **context(),
            'source': f'{record.filename}:{record.lineno}',
        }
        if details := self.details(record):
            entry['exception'] = details
        return hide_token(json.dumps(entry, ensure_ascii=False, default=str))


class TextFormatter(_Formatter):
    """For a person at a terminal."""

    def format(self, record: logging.LogRecord) -> str:
        belongs_to = ''.join(f' {key}={value}' for key, value in context().items())
        text = f'{self.moment(record)} {record.levelname:<8} {record.name}: {record.getMessage()}'
        if belongs_to:
            text += f' [{belongs_to.strip()}]'
        if details := self.details(record):
            text += f'\n{details}'
        return hide_token(text)
