"""
In-process fake of the Telegram Bot API plus a small client that drives the
real aiogram Dispatcher with synthetic updates.

The fake reproduces the Telegram behaviours the bot depends on, so that
broken requests fail in tests the way they fail in production:

* HTML ``parse_mode``: unsupported/unclosed tags and stray ``<`` are rejected
  with "can't parse entities".
* ``callback_data`` longer than 64 bytes is rejected (BUTTON_DATA_INVALID).
* A bot can edit only messages it sent itself.
* Users listed in ``blocked`` answer with 403 "bot was blocked by the user";
  a message to a user in ``unreachable`` fails with 400 "chat not found".
* Outgoing texts that still contain ``{placeholder}`` markers are recorded as
  violations (the fixture fails the test on teardown).
"""
import html
import itertools
import json
import re
import time
from dataclasses import dataclass, field
from typing import Any

from aiogram import Bot, Dispatcher
from aiogram.client.default import Default
from aiogram.client.session.base import BaseSession
from aiogram.exceptions import TelegramNetworkError
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.methods import TelegramMethod
from aiogram.types import InlineKeyboardMarkup, Update

ALLOWED_HTML_TAGS = {
    "b", "strong", "i", "em", "u", "ins", "s", "strike", "del", "span",
    "tg-spoiler", "a", "code", "pre", "blockquote", "tg-emoji",
}
TAG_RE = re.compile(r"<(/?)([a-zA-Z][a-zA-Z0-9-]*)(\s[^<>]*)?>")
PLACEHOLDER_RE = re.compile(r"\{[a-z_]+\}")

TRUE_METHODS = {
    "DeleteMessage", "AnswerCallbackQuery", "SendChatAction",
    "DeleteWebhook", "SetWebhook", "AnswerPreCheckoutQuery", "RefundStarPayment",
}


class FakeApiError(Exception):
    def __init__(self, code: int, description: str):
        self.code = code
        self.description = description


def validate_html(text: str) -> None:
    stack: list[str] = []
    pos = 0
    while (idx := text.find("<", pos)) != -1:
        match = TAG_RE.match(text, idx)
        if not match:
            raise FakeApiError(
                400, f"Bad Request: can't parse entities: unexpected '<' at byte offset {idx}")
        closing, tag = match.group(1), match.group(2).lower()
        if tag not in ALLOWED_HTML_TAGS:
            raise FakeApiError(
                400, f"Bad Request: can't parse entities: Unsupported start tag \"{tag}\"")
        if closing:
            if not stack or stack[-1] != tag:
                raise FakeApiError(
                    400, f"Bad Request: can't parse entities: unmatched end tag \"{tag}\"")
            stack.pop()
        else:
            stack.append(tag)
        pos = match.end()
    if stack:
        raise FakeApiError(
            400, f"Bad Request: can't parse entities: can't find end tag corresponding to \"{stack[-1]}\"")


def rendered(text: str) -> str:
    """Text of an HTML message as the user sees it: tags removed, entities decoded."""
    return html.unescape(TAG_RE.sub("", text))


def validate_markup(markup: Any) -> None:
    if not isinstance(markup, InlineKeyboardMarkup):
        return
    for row in markup.inline_keyboard:
        for button in row:
            if not button.text:
                raise FakeApiError(400, "Bad Request: text buttons are unallowed in the inline keyboard")
            if button.callback_data is not None and len(button.callback_data.encode()) > 64:
                raise FakeApiError(400, "Bad Request: BUTTON_DATA_INVALID")


@dataclass
class SentMessage:
    chat_id: int
    message_id: int
    text: str
    reply_markup: Any = None
    method: str = "SendMessage"


class FakeTelegramSession(BaseSession):
    def __init__(self, bot_user_id: int = 123456789):
        super().__init__()
        self.bot_user_id = bot_user_id
        self.requests: list[TelegramMethod] = []
        self.outbox: list[SentMessage] = []
        self.bot_messages: dict[tuple[int, int], SentMessage] = {}
        self.blocked: set[int] = set()
        # chats where only sendMessage fails (400 "chat not found"): the check before the draw passes
        self.unreachable: set[int] = set()
        # no connection to Telegram: every request fails
        self.down = False
        self.violations: list[str] = []
        self.errors: list[str] = []
        self._ids = itertools.count(1)

    async def close(self) -> None:
        return None

    async def stream_content(self, *args, **kwargs):  # pragma: no cover
        yield b""

    async def make_request(self, bot: Bot, method: TelegramMethod, timeout: int | None = None):
        self.requests.append(method)
        if self.down:
            raise TelegramNetworkError(method=method, message="ClientConnectorError")
        try:
            result = self._handle(bot, method)
            payload = {"ok": True, "result": result}
            status = 200
        except FakeApiError as err:
            self.errors.append(f"{type(method).__name__}: {err.description}")
            payload = {"ok": False, "error_code": err.code, "description": err.description}
            status = err.code
        response = self.check_response(bot, method, status, json.dumps(payload))
        return response.result

    def new_bot_message(self, chat_id: int, text: str = "...") -> SentMessage:
        msg = SentMessage(chat_id=chat_id, message_id=next(self._ids), text=text)
        self.bot_messages[(chat_id, msg.message_id)] = msg
        return msg

    def _check_text(self, bot: Bot, method) -> None:
        parse_mode = method.parse_mode
        if isinstance(parse_mode, Default):
            parse_mode = bot.default[parse_mode.name]
        if not method.text:
            raise FakeApiError(400, "Bad Request: message text is empty")
        if len(method.text) > 4096:
            raise FakeApiError(400, "Bad Request: message is too long")
        if parse_mode == "HTML":
            validate_html(method.text)
        validate_markup(method.reply_markup)
        if PLACEHOLDER_RE.search(method.text):
            self.violations.append(
                f"{type(method).__name__} to {method.chat_id}: unformatted placeholder in {method.text!r}")

    def _message_json(self, chat_id: int, message_id: int, text: str) -> dict:
        return {
            "message_id": message_id,
            "date": int(time.time()),
            "chat": {"id": chat_id, "type": "private"},
            "from": {"id": self.bot_user_id, "is_bot": True, "first_name": "Santa"},
            "text": text,
        }

    def _handle(self, bot: Bot, method) -> Any:
        name = type(method).__name__
        if name in ("SendMessage", "SendChatAction") and int(method.chat_id) in self.blocked:
            raise FakeApiError(403, "Forbidden: bot was blocked by the user")
        if name == "SendMessage" and int(method.chat_id) in self.unreachable:
            raise FakeApiError(400, "Bad Request: chat not found")

        if name == "SendMessage":
            self._check_text(bot, method)
            msg = SentMessage(int(method.chat_id), next(self._ids), method.text, method.reply_markup)
            self.bot_messages[(msg.chat_id, msg.message_id)] = msg
            self.outbox.append(msg)
            return self._message_json(msg.chat_id, msg.message_id, msg.text)

        if name == "SendInvoice":
            msg = SentMessage(int(method.chat_id), next(self._ids), method.title, method.reply_markup, "SendInvoice")
            self.outbox.append(msg)
            return self._message_json(msg.chat_id, msg.message_id, msg.text)

        if name == "SendPhoto":
            validate_html(method.caption or "")
            msg = SentMessage(int(method.chat_id), next(self._ids), method.caption, method.reply_markup, "SendPhoto")
            self.outbox.append(msg)
            return self._message_json(msg.chat_id, msg.message_id, msg.text)

        if name == "EditMessageText":
            key = (int(method.chat_id), int(method.message_id))
            if key not in self.bot_messages:
                raise FakeApiError(400, "Bad Request: message can't be edited")
            self._check_text(bot, method)
            msg = SentMessage(key[0], key[1], method.text, method.reply_markup, "EditMessageText")
            self.bot_messages[key] = msg
            self.outbox.append(msg)
            return self._message_json(msg.chat_id, msg.message_id, msg.text)

        if name in TRUE_METHODS:
            return True

        if name == "GetMe":
            return {"id": self.bot_user_id, "is_bot": True, "first_name": "Santa", "username": "santa_bot"}

        raise AssertionError(f"Unexpected Telegram method in tests: {name}")


@dataclass
class TgUser:
    id: int
    first_name: str = "User"
    username: str | None = None
    last_name: str | None = None

    def as_json(self) -> dict:
        data = {"id": self.id, "is_bot": False, "first_name": self.first_name}
        if self.username:
            data["username"] = self.username
        if self.last_name:
            data["last_name"] = self.last_name
        return data

    def chat_json(self) -> dict:
        data = {"id": self.id, "type": "private", "first_name": self.first_name}
        if self.username:
            data["username"] = self.username
        if self.last_name:
            data["last_name"] = self.last_name
        return data


@dataclass
class TgClient:
    """Drives the real dispatcher the way Telegram would."""
    dp: Dispatcher
    bot: Bot
    api: FakeTelegramSession
    users: dict[int, TgUser] = field(default_factory=dict)

    def __post_init__(self):
        self._update_ids = itertools.count(1)
        self._user_msg_ids = itertools.count(100_000)

    def user(self, user_id: int, first_name: str = "User", username: str | None = None,
             last_name: str | None = None) -> TgUser:
        self.users[user_id] = TgUser(user_id, first_name, username, last_name)
        return self.users[user_id]

    def _get_user(self, user_id: int) -> TgUser:
        return self.users.setdefault(user_id, TgUser(user_id))

    async def _feed(self, update: dict) -> Any:
        update["update_id"] = next(self._update_ids)
        return await self.dp.feed_update(self.bot, Update.model_validate(update, context={"bot": self.bot}))

    @staticmethod
    def _chat(user: TgUser, group_id: int | None) -> dict:
        if group_id is None:
            return user.chat_json()
        return {"id": group_id, "type": "supergroup", "title": "Friends"}

    async def send(self, user_id: int, text: str | None = None, group_id: int | None = None, **content) -> Any:
        """A message from the user; with group_id, in that group chat."""
        user = self._get_user(user_id)
        message = {
            "message_id": next(self._user_msg_ids),
            "date": int(time.time()),
            "chat": self._chat(user, group_id),
            "from": user.as_json(),
            **content,
        }
        if text is not None:
            message["text"] = text
        return await self._feed({"message": message})

    async def send_sticker(self, user_id: int) -> Any:
        return await self.send(user_id, sticker={
            "file_id": "sticker", "file_unique_id": "sticker", "type": "regular",
            "width": 512, "height": 512, "is_animated": False, "is_video": False,
        })

    async def click(self, user_id: int, data: str, message_id: int | None = None,
                    group_id: int | None = None) -> Any:
        user = self._get_user(user_id)
        if message_id is None:
            last = self.last_message(user_id)
            message_id = last.message_id if last else self.api.new_bot_message(user_id).message_id
        text = self.api.bot_messages.get((user_id, message_id), SentMessage(user_id, message_id, "...")).text
        return await self._feed({"callback_query": {
            "id": str(next(self._update_ids)),
            "from": user.as_json(),
            "chat_instance": "ci",
            "data": data,
            "message": {
                "message_id": message_id,
                "date": int(time.time()),
                "chat": self._chat(user, group_id),
                "from": {"id": self.api.bot_user_id, "is_bot": True, "first_name": "Santa"},
                "text": text,
            },
        }})

    def _ctx(self, user_id: int) -> FSMContext:
        key = StorageKey(bot_id=self.bot.id, chat_id=user_id, user_id=user_id)
        return FSMContext(storage=self.dp.storage, key=key)

    async def state(self, user_id: int) -> str | None:
        return await self._ctx(user_id).get_state()

    async def data(self, user_id: int) -> dict:
        return await self._ctx(user_id).get_data()

    def messages(self, user_id: int) -> list[SentMessage]:
        return [m for m in self.api.outbox if m.chat_id == user_id]

    def rendered_texts(self, user_id: int) -> str:
        """All messages to the user joined, as displayed by Telegram (HTML rendered)."""
        return "\n".join(rendered(m.text) for m in self.messages(user_id))

    def last_message(self, user_id: int) -> SentMessage | None:
        msgs = self.messages(user_id)
        return msgs[-1] if msgs else None

    def last_text(self, user_id: int) -> str:
        msg = self.last_message(user_id)
        assert msg is not None, f"bot sent nothing to {user_id}"
        return msg.text

    def buttons(self, user_id: int) -> dict[str, Any]:
        """text -> callback_data of the last message keyboard sent to the user."""
        msg = self.last_message(user_id)
        markup = msg.reply_markup if msg else None
        if not isinstance(markup, InlineKeyboardMarkup):
            return {}
        return {b.text: b.callback_data for row in markup.inline_keyboard for b in row}

    def callback_data(self, user_id: int) -> list[str]:
        return [d for d in self.buttons(user_id).values() if d]
