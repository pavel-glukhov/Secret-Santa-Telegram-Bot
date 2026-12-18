"""
Safe building of Telegram HTML messages.

The bot sends messages with parse_mode=HTML, while translation templates are
trusted HTML and everything users type (room names, budgets, wishes, names,
addresses, chat messages...) is untrusted text. Untrusted values must be
escaped, otherwise a '<' in a wish makes Telegram reject the whole message.

    format_html(lang.some.template, room_name=room.name, wish=wish)

SafeHtml marks a value that is already valid HTML (e.g. a fragment built with
format_html) so that it is not escaped twice.
"""
import html
from typing import Any


class SafeHtml(str):
    """A string that is already valid Telegram HTML."""


def escape(value: Any) -> Any:
    """Escape a value for Telegram HTML; SafeHtml and None are returned as is."""
    if value is None or isinstance(value, SafeHtml):
        return value
    return html.escape(str(value), quote=False)


def format_html(template: str, **values: Any) -> SafeHtml:
    """str.format for a trusted HTML template with untrusted values."""
    return SafeHtml(template.format(**{key: escape(value) for key, value in values.items()}))
