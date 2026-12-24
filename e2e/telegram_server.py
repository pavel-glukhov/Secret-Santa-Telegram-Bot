"""
An emulator of the Telegram Bot API for the end-to-end tests: the real bot,
in its container, talks to it as to Telegram (TELEGRAM_API_SERVER), and the
tests act for the users through its control API under /e2e.

It reproduces the Telegram behaviours the bot depends on:

* HTML parse mode: unsupported or unclosed tags are rejected;
* callback_data longer than 64 bytes is rejected;
* editing a message to the same text and keyboard: "message is not modified";
* a user who never started the bot, or blocked it, cannot be written to;
* a callback query is answered once; a button can be pressed only if the
  message shown to the user has it;
* flood limits: more than GLOBAL_PER_SECOND messages a second in all, or more
  than CHAT_BURST to one chat in a second, are answered 429 with retry_after;
* a test can make the next calls of a method fail (429, 403, 400...);
* payments in Telegram Stars: an invoice, the pre-checkout query the bot must
  answer, the successful payment after an "ok", a refund of a known charge once.

    python -m e2e.telegram_server        (port 8081)
"""
import asyncio
import itertools
import json
import logging
import time
from typing import Any

from aiohttp import web

from tests.fake_telegram import PLACEHOLDER_RE, FakeApiError, rendered, validate_html

logger = logging.getLogger("telegram-emulator")

PORT = 8081
BOT = {"id": 7000000001, "is_bot": True, "first_name": "Secret Santa e2e", "username": "santa_e2e_bot",
       "can_join_groups": True, "can_read_all_group_messages": False, "supports_inline_queries": False,
       "can_connect_to_business": False, "has_main_web_app": False, "can_manage_bots": False,
       "supports_join_request_queries": False, "supports_guest_queries": False,
       "needs_inline_query_location": False, "has_topics_enabled": False,
       "allows_users_to_create_topics": False, "has_topic_sidebar": False}
MAX_LONG_POLL = 20
# Telegram: about 30 messages a second to different chats, about one a second to one chat
# (short bursts pass); exceeding it is answered 429
GLOBAL_PER_SECOND = 30
CHAT_BURST = 5


class ApiError(FakeApiError):
    def __init__(self, code: int, description: str, retry_after: int | None = None):
        super().__init__(code, description)
        self.retry_after = retry_after


class Emulator:
    def __init__(self):
        self.reset()

    def reset(self) -> None:
        self.users: dict[int, dict] = {}
        self.started: set[int] = set()
        self.blocked: set[int] = set()
        self.updates: list[dict] = []
        self.update_ids = itertools.count(1)
        self.confirmed = 0
        self.message_ids = itertools.count(1)
        self.messages: dict[tuple[int, int], dict] = {}
        self.events: list[dict] = []
        self.callbacks: dict[str, dict] = {}
        self.callback_ids = itertools.count(1)
        self.errors: list[str] = []
        self.violations: list[str] = []
        self.calls: dict[str, int] = {}
        self.failures: list[dict] = []
        self.sent_times: list[tuple[float, int]] = []
        self.throttled: list[str] = []
        self.groups: dict[int, str] = {}
        self.invoices: dict[int, dict] = {}
        self.checkouts: dict[str, dict] = {}
        self.charges: dict[str, dict] = {}
        self.checkout_ids = itertools.count(1)
        self.new_update = asyncio.Event()

    def event(self, kind: str, chat_id: int, **data) -> dict:
        record = {"seq": len(self.events) + 1, "kind": kind, "chat_id": chat_id, "time": time.time(), **data}
        self.events.append(record)
        return record

    def add_update(self, update: dict) -> int:
        update["update_id"] = next(self.update_ids)
        self.updates.append(update)
        self.new_update.set()
        return update["update_id"]

    def chat_json(self, chat_id: int) -> dict:
        if chat_id in self.groups:
            return {"id": chat_id, "type": "group", "title": self.groups[chat_id]}
        user = self.users[chat_id]
        return {"id": chat_id, "type": "private", "first_name": user["first_name"],
                **({"username": user["username"]} if user.get("username") else {})}

    def message_json(self, chat_id: int, message_id: int, text: str, reply_markup: Any = None,
                     from_bot: bool = True, sender: int | None = None) -> dict:
        message = {
            "message_id": message_id,
            "date": int(time.time()),
            "chat": self.chat_json(chat_id),
            "from": BOT if from_bot else self.users[sender or chat_id],
            "text": text,
        }
        if reply_markup:
            message["reply_markup"] = reply_markup
        return message

    def check_text(self, method: str, params: dict) -> None:
        text = params.get("text") or ""
        if not text:
            raise FakeApiError(400, "Bad Request: message text is empty")
        if len(text) > 4096:
            raise FakeApiError(400, "Bad Request: message is too long")
        if params.get("parse_mode") == "HTML":
            validate_html(text)
        for row in (params.get("reply_markup") or {}).get("inline_keyboard", []):
            for button in row:
                if not button.get("text"):
                    raise FakeApiError(400, "Bad Request: text buttons are unallowed in the inline keyboard")
                if len(button.get("callback_data", "").encode()) > 64:
                    raise FakeApiError(400, "Bad Request: BUTTON_DATA_INVALID")
        if PLACEHOLDER_RE.search(text):
            self.violations.append(f"{method} to {params.get('chat_id')}: unformatted placeholder in {text!r}")

    def check_recipient(self, chat_id: int) -> None:
        if chat_id in self.groups:
            return
        if chat_id not in self.users or chat_id not in self.started:
            raise FakeApiError(403, "Forbidden: bot can't initiate conversation with a user")
        if chat_id in self.blocked:
            raise FakeApiError(403, "Forbidden: bot was blocked by the user")

    def injected_failure(self, method: str, params: dict) -> None:
        for failure in self.failures:
            if failure["method"].lower() != method.lower() or failure["times"] <= 0:
                continue
            if failure.get("chat_id") and str(failure["chat_id"]) != str(params.get("chat_id")):
                continue
            failure["times"] -= 1
            raise ApiError(failure["code"], failure["description"], failure.get("retry_after"))

    def check_flood(self, chat_id: int) -> None:
        now = time.time()
        self.sent_times = [(t, c) for t, c in self.sent_times if now - t < 1]
        if len(self.sent_times) >= GLOBAL_PER_SECOND:
            self.throttled.append(f"{GLOBAL_PER_SECOND}+ messages a second in all (to {chat_id})")
            raise ApiError(429, "Too Many Requests: retry after 1", 1)
        if sum(1 for _, c in self.sent_times if c == chat_id) >= CHAT_BURST:
            self.throttled.append(f"{CHAT_BURST}+ messages a second to {chat_id}")
            raise ApiError(429, "Too Many Requests: retry after 1", 1)
        self.sent_times.append((now, chat_id))

    async def call(self, method: str, params: dict) -> Any:
        self.calls[method] = self.calls.get(method, 0) + 1
        self.injected_failure(method, params)
        handler = getattr(self, f"api_{method.lower()}", None)
        if handler is None:
            raise FakeApiError(404, f"Not Found: method {method} is not emulated")
        return await handler(params)

    async def api_getme(self, params: dict) -> dict:
        return BOT

    async def api_deletewebhook(self, params: dict) -> bool:
        return True

    async def api_setwebhook(self, params: dict) -> bool:
        return True

    async def api_getupdates(self, params: dict) -> list[dict]:
        offset = int(params.get("offset") or 0)
        if offset:
            self.confirmed = max(self.confirmed, offset - 1)
            self.updates = [u for u in self.updates if u["update_id"] >= offset]
        timeout = min(float(params.get("timeout") or 0), MAX_LONG_POLL)
        if not self.updates and timeout:
            self.new_update.clear()
            try:
                await asyncio.wait_for(self.new_update.wait(), timeout)
            except TimeoutError:
                pass
        limit = int(params.get("limit") or 100)
        return self.updates[:limit]

    async def api_sendmessage(self, params: dict) -> dict:
        chat_id = int(params["chat_id"])
        self.check_recipient(chat_id)
        self.check_text("sendMessage", params)
        self.check_flood(chat_id)
        message_id = next(self.message_ids)
        stored = {"text": params["text"], "reply_markup": params.get("reply_markup"), "from_bot": True}
        self.messages[(chat_id, message_id)] = stored
        self.event("send", chat_id, message_id=message_id, text=params["text"],
                   reply_markup=params.get("reply_markup"))
        return self.message_json(chat_id, message_id, params["text"], params.get("reply_markup"))

    async def api_editmessagetext(self, params: dict) -> dict:
        chat_id, message_id = int(params["chat_id"]), int(params["message_id"])
        stored = self.messages.get((chat_id, message_id))
        if stored is None or not stored["from_bot"] or stored.get("deleted"):
            raise FakeApiError(400, "Bad Request: message can't be edited")
        if chat_id in self.blocked:
            raise FakeApiError(403, "Forbidden: bot was blocked by the user")
        self.check_text("editMessageText", params)
        if stored["text"] == params["text"] and stored["reply_markup"] == params.get("reply_markup"):
            raise FakeApiError(400, "Bad Request: message is not modified: specified new message content "
                                    "and reply markup are exactly the same as a current content and reply markup "
                                    "of the message")
        stored.update(text=params["text"], reply_markup=params.get("reply_markup"))
        self.event("edit", chat_id, message_id=message_id, text=params["text"],
                   reply_markup=params.get("reply_markup"))
        return self.message_json(chat_id, message_id, params["text"], params.get("reply_markup"))

    async def api_deletemessage(self, params: dict) -> bool:
        chat_id, message_id = int(params["chat_id"]), int(params["message_id"])
        stored = self.messages.get((chat_id, message_id))
        if stored is None or stored.get("deleted"):
            raise FakeApiError(400, "Bad Request: message to delete not found")
        stored["deleted"] = True
        self.event("delete", chat_id, message_id=message_id, from_bot=stored["from_bot"])
        return True

    async def api_answercallbackquery(self, params: dict) -> bool:
        callback = self.callbacks.get(params["callback_query_id"])
        if callback is None or callback["answered"]:
            raise FakeApiError(400, "Bad Request: query is too old and response timeout expired "
                                    "or query ID is invalid")
        callback.update(answered=True, answer_text=params.get("text"), alert=params.get("show_alert"),
                        answered_after=time.time() - callback["time"])
        return True

    async def api_sendphoto(self, params: dict) -> dict:
        chat_id = int(params["chat_id"])
        self.check_recipient(chat_id)
        picture = params["photo"]
        if isinstance(picture, str) and picture.startswith("attach://"):
            picture = params.get(picture.removeprefix("attach://"))
        content = picture.file.read() if hasattr(picture, "file") else b""
        if not content.startswith(b"\x89PNG"):
            raise FakeApiError(400, "Bad Request: IMAGE_PROCESS_FAILED")
        caption = params.get("caption", "")
        self.check_text("sendPhoto", {**params, "text": caption})
        if len(caption) > 1024:
            raise FakeApiError(400, "Bad Request: message caption is too long")
        self.check_flood(chat_id)
        message_id = next(self.message_ids)
        self.messages[(chat_id, message_id)] = {"text": caption, "reply_markup": params.get("reply_markup"),
                                                "from_bot": True}
        self.event("photo", chat_id, message_id=message_id, caption=caption, size=len(content))
        message = self.message_json(chat_id, message_id, caption, params.get("reply_markup"))
        del message["text"]
        message["caption"] = caption
        message["photo"] = [{"file_id": f"photo{message_id}", "file_unique_id": f"p{message_id}",
                             "width": 400, "height": 400, "file_size": len(content)}]
        return message

    async def api_sendinvoice(self, params: dict) -> dict:
        chat_id = int(params["chat_id"])
        self.check_recipient(chat_id)
        prices = params["prices"] if isinstance(params["prices"], list) else json.loads(params["prices"])
        if params.get("currency") == "XTR" and (len(prices) != 1 or params.get("provider_token")):
            raise FakeApiError(400, "Bad Request: invoices in Telegram Stars take one price and no provider")
        amount = sum(int(p["amount"]) for p in prices)
        message_id = next(self.message_ids)
        self.invoices[chat_id] = {"payload": params["payload"], "currency": params["currency"], "amount": amount,
                                  "title": params["title"]}
        self.messages[(chat_id, message_id)] = {"text": params["title"], "reply_markup": None, "from_bot": True}
        self.event("invoice", chat_id, message_id=message_id, title=params["title"], payload=params["payload"],
                   currency=params["currency"], amount=amount)
        message = self.message_json(chat_id, message_id, params["title"])
        del message["text"]
        message["invoice"] = {"title": params["title"], "description": params["description"],
                              "start_parameter": "", "currency": params["currency"], "total_amount": amount}
        return message

    def user_pays(self, user_id: int) -> dict:
        """The user presses "Pay" under the last invoice: Telegram asks the bot first."""
        invoice = self.invoices.get(user_id)
        if invoice is None:
            raise web.HTTPBadRequest(text=json.dumps({"error": f"no invoice shown to {user_id}"}))
        query_id = f"pcq{next(self.checkout_ids)}"
        self.checkouts[query_id] = {"user_id": user_id, **invoice, "answered": None}
        self.event("user_pay", user_id, query_id=query_id, amount=invoice["amount"])
        update_id = self.add_update({"pre_checkout_query": {
            "id": query_id, "from": self.users[user_id], "currency": invoice["currency"],
            "total_amount": invoice["amount"], "invoice_payload": invoice["payload"]}})
        return {"update_id": update_id, "query_id": query_id, "seq": len(self.events)}

    async def api_answerprecheckoutquery(self, params: dict) -> bool:
        checkout = self.checkouts.get(params["pre_checkout_query_id"])
        if checkout is None or checkout["answered"] is not None:
            raise FakeApiError(400, "Bad Request: query is too old and response timeout expired "
                                    "or query ID is invalid")
        ok = params.get("ok") in (True, "true", "True")
        checkout["answered"] = ok
        user_id = checkout["user_id"]
        self.event("checkout", user_id, ok=ok, error=params.get("error_message"))
        if ok:
            charge = f"stxE2E{params['pre_checkout_query_id']}"
            self.charges[charge] = {"user_id": user_id, "amount": checkout["amount"], "refunded": False}
            message_id = next(self.message_ids)
            message = self.message_json(user_id, message_id, "", from_bot=False, sender=user_id)
            del message["text"]
            message["successful_payment"] = {
                "currency": checkout["currency"], "total_amount": checkout["amount"],
                "invoice_payload": checkout["payload"], "telegram_payment_charge_id": charge,
                "provider_payment_charge_id": ""}
            self.add_update({"message": message})
        return True

    async def api_refundstarpayment(self, params: dict) -> bool:
        charge = self.charges.get(params["telegram_payment_charge_id"])
        if charge is None or charge["user_id"] != int(params["user_id"]):
            raise FakeApiError(400, "Bad Request: CHARGE_NOT_FOUND")
        if charge["refunded"]:
            raise FakeApiError(400, "Bad Request: CHARGE_ALREADY_REFUNDED")
        charge["refunded"] = True
        self.event("refund", int(params["user_id"]), charge=params["telegram_payment_charge_id"])
        return True

    async def api_sendchataction(self, params: dict) -> bool:
        self.check_recipient(int(params["chat_id"]))
        return True

    def user_sends(self, user_id: int, text: str, group_id: int | None = None) -> dict:
        """A message of the user to the bot, or to a group the bot is in (group_id)."""
        chat_id = group_id or user_id
        if group_id:
            self.groups.setdefault(group_id, f"Group {group_id}")
        message_id = next(self.message_ids)
        self.messages[(chat_id, message_id)] = {"text": text, "reply_markup": None, "from_bot": False}
        message = self.message_json(chat_id, message_id, text, from_bot=False, sender=user_id)
        if text.startswith("/"):
            message["entities"] = [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}]
            if text.split()[0] == "/start" and not group_id:
                self.started.add(user_id)
        self.event("user_message", chat_id, message_id=message_id, text=text)
        update_id = self.add_update({"message": message})
        return {"update_id": update_id, "message_id": message_id, "seq": len(self.events)}

    @staticmethod
    def buttons_of(stored: dict) -> list[dict]:
        return [b for row in (stored["reply_markup"] or {}).get("inline_keyboard", []) for b in row]

    def user_clicks(self, user_id: int, message_id: int | None, text: str | None, data: str | None) -> dict:
        """The button is looked for in message_id, or in the shown messages from the newest one up."""
        def matches(button: dict) -> bool:
            return "callback_data" in button and ((text is not None and button["text"] == text)
                                                  or (data is not None and button["callback_data"] == data))

        shown = sorted((mid for (chat, mid), m in self.messages.items()
                        if chat == user_id and m["from_bot"] and not m.get("deleted")
                        and (message_id is None or mid == message_id)), reverse=True)
        found = next(((mid, b) for mid in shown for b in self.buttons_of(self.messages[(user_id, mid)])
                      if matches(b)), None)
        if found is None:
            last = self.messages[(user_id, shown[0])] if shown else {"reply_markup": None}
            raise web.HTTPBadRequest(text=json.dumps({
                "error": f"no button {text or data!r} shown to {user_id}",
                "last_buttons": [b["text"] for b in self.buttons_of(last)]}))
        message_id, button = found
        stored = self.messages[(user_id, message_id)]
        callback_id = str(next(self.callback_ids))
        self.callbacks[callback_id] = {"answered": False, "time": time.time(), "data": button["callback_data"],
                                       "user_id": user_id}
        self.event("user_click", user_id, message_id=message_id, text=button["text"], data=button["callback_data"])
        update_id = self.add_update({"callback_query": {
            "id": callback_id,
            "from": self.users[user_id],
            "chat_instance": f"ci{user_id}",
            "data": button["callback_data"],
            "message": self.message_json(user_id, message_id, stored["text"], stored["reply_markup"]),
        }})
        return {"update_id": update_id, "callback_id": callback_id, "message_id": message_id,
                "seq": len(self.events)}


emulator = Emulator()


async def bot_api(request: web.Request) -> web.Response:
    method = request.match_info["method"]
    if request.content_type == "application/json":
        params = await request.json()
    else:
        params = dict(await request.post())
    for key in ("reply_markup", "link_preview_options", "allowed_updates"):
        if isinstance(params.get(key), str):
            params[key] = json.loads(params[key])
    try:
        result = await emulator.call(method, params)
        return web.json_response({"ok": True, "result": result})
    except FakeApiError as e:
        emulator.errors.append(f"{method} to {params.get('chat_id', '-')}: {e.description}")
        body = {"ok": False, "error_code": e.code, "description": e.description}
        if getattr(e, "retry_after", None):
            body["parameters"] = {"retry_after": e.retry_after}
        return web.json_response(body, status=e.code)


async def control(request: web.Request) -> web.Response:
    action = request.match_info["action"]
    body = await request.json() if request.can_read_body else {}
    e = emulator
    if action == "health":
        return web.json_response({"ok": True})
    if action == "reset":
        e.reset()
        return web.json_response({"ok": True})
    if action == "user":
        user = {"id": int(body["id"]), "is_bot": False, "first_name": body["first_name"]}
        for key in ("last_name", "username", "language_code"):
            if body.get(key):
                user[key] = body[key]
        e.users[user["id"]] = user
        return web.json_response(user)
    if action == "send":
        return web.json_response(e.user_sends(int(body["user_id"]), body["text"], body.get("group_id")))
    if action == "fail":
        e.failures.append({"method": body["method"], "chat_id": body.get("chat_id"), "code": int(body["code"]),
                           "description": body["description"], "retry_after": body.get("retry_after"),
                           "times": int(body.get("times", 1))})
        return web.json_response({"ok": True})
    if action == "click":
        return web.json_response(e.user_clicks(int(body["user_id"]), body.get("message_id"),
                                               body.get("text"), body.get("data")))
    if action == "pay":
        return web.json_response(e.user_pays(int(body["user_id"])))
    if action == "block":
        (e.blocked.add if body.get("blocked", True) else e.blocked.discard)(int(body["user_id"]))
        return web.json_response({"ok": True})
    if action == "status":
        since = int(request.query.get("since", 0))
        return web.json_response({
            "events": [ev for ev in e.events if ev["seq"] > since],
            "confirmed": e.confirmed,
            "pending": [u["update_id"] for u in e.updates if u["update_id"] > e.confirmed],
            "callbacks": e.callbacks,
            "errors": e.errors,
            "violations": e.violations,
            "throttled": e.throttled,
            "failures": e.failures,
            "calls": e.calls,
        })
    if action == "messages":
        user_id = int(request.query["user_id"])
        return web.json_response([
            {"message_id": mid, **m, "rendered": rendered(m["text"])}
            for (chat, mid), m in sorted(e.messages.items()) if chat == user_id
        ])
    raise web.HTTPNotFound()


def make_app() -> web.Application:
    app = web.Application()
    app.router.add_route("*", "/e2e/{action}", control)
    app.router.add_route("*", "/bot{token}/{method}", bot_api)
    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    web.run_app(make_app(), port=PORT, access_log=None)
