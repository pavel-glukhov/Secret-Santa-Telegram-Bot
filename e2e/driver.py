"""
The test side of the e2e stack: users that write to the bot and press its
buttons through the Telegram emulator, and access to the containers
(database, Redis, running code in the bot container).
"""
import json
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

import requests

from tests.fake_telegram import rendered

ROOT = Path(__file__).resolve().parents[1]
EMULATOR = "http://127.0.0.1:18081/e2e"
COMPOSE = ["docker", "compose", "-f", str(ROOT / "e2e" / "docker-compose.yaml"),
           "--env-file", str(ROOT / ".env.e2e")]
# the bot is quiet this long after an update: it has answered
QUIET = 0.6
TIMEOUT = 15


def emulator(action: str, body: dict | None = None, **query) -> dict | list:
    if body is None:
        response = requests.get(f"{EMULATOR}/{action}", params=query, timeout=10)
    else:
        response = requests.post(f"{EMULATOR}/{action}", json=body, timeout=10)
    if response.status_code != 200:
        raise AssertionError(f"emulator {action}: {response.status_code} {response.text}")
    return response.json()


def status(since: int = 0) -> dict:
    return emulator("status", since=since)


def last_seq() -> int:
    events = status()["events"]
    return events[-1]["seq"] if events else 0


def wait_quiet(since: int, update_id: int | None = None, callback_id: str | None = None,
               expect_reply: bool = True, timeout: float = TIMEOUT) -> list[dict]:
    """
    Wait until the bot took the update, answered the button (callback_id) and
    then sent nothing for QUIET seconds; returns the events after `since`.
    """
    deadline = time.monotonic() + timeout
    last_change, seen = time.monotonic(), -1
    while time.monotonic() < deadline:
        state = status(since)
        events = [e for e in state["events"] if e["kind"] not in ("user_message", "user_click")]
        taken = update_id is None or state["confirmed"] >= update_id
        answered = callback_id is None or state["callbacks"].get(callback_id, {}).get("answered")
        if len(events) != seen:
            seen, last_change = len(events), time.monotonic()
        if taken and answered and (events or not expect_reply) and time.monotonic() - last_change >= QUIET:
            return state["events"]
        time.sleep(0.1)
    raise AssertionError(f"the bot did not answer in {timeout} s (update {update_id}, callback {callback_id})")


@dataclass
class Message:
    message_id: int
    text: str
    html: str
    buttons: dict[str, str]

    @classmethod
    def of(cls, data: dict) -> "Message":
        markup = data.get("reply_markup") or {}
        buttons = {b["text"]: b.get("callback_data") or b.get("url") or "switch_inline"
                   for row in markup.get("inline_keyboard", []) for b in row}
        return cls(data["message_id"], rendered(data["text"]), data["text"], buttons)


class User:
    def __init__(self, user_id: int, first_name: str, last_name: str | None = None,
                 username: str | None = None, language_code: str = "en"):
        self.id = user_id
        self.first_name = first_name
        self.profile = {"id": user_id, "first_name": first_name, "last_name": last_name,
                        "username": username, "language_code": language_code}
        emulator("user", self.profile)

    def send(self, text: str, expect_reply: bool = True, group_id: int | None = None) -> list[Message]:
        """Write to the bot (or to a group with the bot); returns what it sent or edited for this user."""
        since = last_seq()
        sent = emulator("send", {"user_id": self.id, "text": text, "group_id": group_id})
        return self._received(wait_quiet(since, update_id=sent["update_id"], expect_reply=expect_reply))

    def pay(self) -> list[Message]:
        """Pay the last invoice: the bot answers the pre-checkout query, then gets the payment."""
        since = last_seq()
        paid = emulator("pay", {"user_id": self.id})
        return self._received(wait_quiet(since, update_id=paid["update_id"], expect_reply=False))

    def click(self, text: str | None = None, data: str | None = None, message_id: int | None = None,
              expect_reply: bool = True) -> list[Message]:
        """Press a button of the last message with buttons (or of message_id)."""
        since = last_seq()
        pressed = emulator("click", {"user_id": self.id, "text": text, "data": data, "message_id": message_id})
        return self._received(wait_quiet(since, update_id=pressed["update_id"],
                                         callback_id=pressed["callback_id"], expect_reply=expect_reply))

    def _received(self, events: list[dict]) -> list[Message]:
        return [Message.of(e) for e in events if e["chat_id"] == self.id and e["kind"] in ("send", "edit")]

    def messages(self) -> list[Message]:
        """Every message of the chat from the bot, as it is shown now (deleted ones left out)."""
        return [Message.of(m) for m in emulator("messages", user_id=self.id)
                if m["from_bot"] and not m.get("deleted")]

    def last(self) -> Message:
        shown = self.messages()
        assert shown, f"the bot sent nothing to {self.first_name}"
        return shown[-1]

    def buttons(self) -> dict[str, str]:
        with_buttons = [m for m in self.messages() if m.buttons]
        return with_buttons[-1].buttons if with_buttons else {}

    def block(self, blocked: bool = True) -> None:
        emulator("block", {"user_id": self.id, "blocked": blocked})


def fail_next(method: str, code: int, description: str, times: int = 1, chat_id: int | None = None,
              retry_after: int | None = None) -> None:
    """The next `times` calls of the Bot API method (to chat_id) fail as Telegram would answer."""
    emulator("fail", {"method": method, "code": code, "description": description, "times": times,
                      "chat_id": chat_id, "retry_after": retry_after})


def compose(*args: str, check: bool = True) -> str:
    result = subprocess.run(COMPOSE + list(args), cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    if check and result.returncode:
        raise AssertionError(f"docker compose {' '.join(args)}: {result.stderr or result.stdout}")
    return result.stdout


def env() -> dict[str, str]:
    pairs = (line.split("=", 1) for line in (ROOT / ".env.e2e").read_text(encoding="utf-8").splitlines()
             if "=" in line and not line.startswith("#"))
    return {k.strip(): v.strip() for k, v in pairs}


def sql(query: str) -> list[list[str]]:
    """Rows of a query in the e2e PostgreSQL."""
    e = env()
    out = compose("exec", "-T", "db", "psql", "-U", e["DATABASE_USER"], "-d", e["DATABASE_NAME"],
                  "-tA", "-F", "\t", "-c", query)
    return [line.split("\t") for line in out.splitlines() if line]


def redis(*command: str) -> str:
    e = env()
    return compose("exec", "-T", "redis", "redis-cli", "-a", e["REDIS_PASSWORD"], "--no-auth-warning",
                   *command).strip()


def in_bot(code: str) -> str:
    """Run Python in the bot container (its settings, services and the emulator)."""
    return compose("exec", "-T", "backend", "python", "-c", code)


def run_job(function: str, **kwargs) -> None:
    """
    Run a scheduler job now in the bot container, as the scheduler would at
    its time. The scheduler is started paused: a job looks up other jobs in
    the Redis store as in the running bot, and runs nothing else. The texts
    are loaded as at the start of the bot: this is a process of its own.
    """
    module, name = function.rsplit(".", 1)
    in_bot("import asyncio\n"
           "from app.bot.languages.loader import load_translations\n"
           "from app.core.config.app_config import load_config\n"
           "from app.core.scheduler import scheduler\n"
           f"from {module} import {name}\n"
           "load_translations(load_config().bot.language_folder)\n"
           "async def main():\n"
           "    scheduler.start(paused=True)\n"
           f"    await {name}(**{json.dumps(kwargs)})\n"
           "asyncio.run(main())")
