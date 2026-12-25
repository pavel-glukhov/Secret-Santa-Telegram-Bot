"""The admin panel (Mini App): the init data check, the API, the /admin command."""
import asyncio
import hashlib
import hmac
import json
import re
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import pytest
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient

from app.bot.communication import broadcast
from app.core import runtime
from app.core.config.app_config import load_config
from app.core.database.models import GameResult
from app.core.database.repo import admin_search
from app.core.redis import get_redis_client
from app.core.scheduler.operations import TaskScheduler
from app.web.register_routers import register_fastapi_routers
from app.web.routers import admin as panel
from app.core.encryption import CryptData
from tests.factories import make_room, make_user

CRYPT = CryptData(load_config().encryption.key)
ADMIN, SUPER, U1, U2 = 1001, 1002, 2001, 2002
ROOM = 791401


def job():
    """A job function the RedisJobStore can store by reference."""


def init_data(user_id: int, token: str | None = None, auth_date: float | None = None, **user) -> str:
    """Init data signed the way Telegram signs it for a Mini App."""
    fields = {
        "auth_date": str(int(auth_date if auth_date is not None else time.time())),
        "query_id": "AAH",
        "user": json.dumps({"id": user_id, "first_name": "Admin", "language_code": "en", **user},
                           separators=(",", ":")),
    }
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", (token or load_config().bot.token).encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


@pytest.fixture(autouse=True)
def admin_chat(monkeypatch):
    monkeypatch.setattr(load_config().bot, "admin_chat_id", str(ADMIN))


@pytest.fixture
async def users(session):
    await make_user(session, ADMIN, language="ru", first_name="Dan")
    await make_user(session, SUPER, language="eng", is_superuser=True)
    await make_user(session, U1, language="eng", first_name="Alice", last_name="Smith", username="alice_s",
                    encrypted_address=CRYPT.encrypt("secret-address"),
                    encrypted_number=CRYPT.encrypt("secret-phone"))
    await make_user(session, U2, language="uk", first_name="Boris", is_active=False)


@pytest.fixture
async def client(db_engine, redis_server, running_scheduler):
    app = FastAPI()
    register_fastapi_routers(app)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="https://santa.example.com") as c:
        yield c


def auth(user_id: int = ADMIN, **kwargs) -> dict:
    return {"X-Telegram-Init-Data": init_data(user_id, **kwargs)}


async def test_the_page_is_served_with_a_strict_policy(client):
    page = await client.get("/admin")
    assert page.status_code == 200 and "telegram-web-app.js" in page.text
    policy = page.headers["content-security-policy"]
    assert "script-src 'self' https://telegram.org;" in policy and "unsafe-inline" not in policy.split("style")[0]
    script = await client.get("/admin/app.js")
    assert script.status_code == 200 and "textContent" in script.text


async def test_the_page_gets_its_texts_before_its_script(client):
    page = (await client.get("/admin")).text
    assert 0 < page.index("/admin/texts.js") < page.index("/admin/app.js")
    script = await client.get("/admin/texts.js")
    assert script.headers["content-type"].startswith("text/javascript")
    texts = json.loads(script.text.split("const TEXTS = ", 1)[1].rstrip().removesuffix(";"))
    assert set(texts) == {"eng", "ru", "uk", "kaz"}


def test_the_panel_has_every_text_in_every_language():
    texts = {file.stem: json.loads(file.read_text(encoding="utf-8"))
             for file in (panel.APP_DIR / "texts").glob("*.json")}
    page = (panel.APP_DIR / "app.js").read_text(encoding="utf-8") \
        + (panel.APP_DIR / "index.html").read_text(encoding="utf-8")
    used = set(re.findall(r'\bt\("(\w+)"', page)) | set(re.findall(r'data-t(?:-\w+)?="(\w+)"', page))
    assert used <= set(texts["eng"])
    for language, body in texts.items():
        assert set(body) == set(texts["eng"]), language
        for key, text in body.items():
            assert set(re.findall(r"{\w+}", text)) == set(re.findall(r"{\w+}", texts["eng"][key])), (language, key)


async def test_the_api_needs_init_data_signed_with_the_bot_token(client, users):
    assert (await client.get("/admin/api/overview")).status_code == 401
    forged = {"X-Telegram-Init-Data": init_data(ADMIN, token="1:another-bot")}
    assert (await client.get("/admin/api/overview", headers=forged)).status_code == 401
    tampered = init_data(ADMIN).replace("Admin", "Admim")
    assert (await client.get("/admin/api/overview", headers={"X-Telegram-Init-Data": tampered})).status_code == 401


async def test_old_init_data_is_refused(client, users):
    day_ago = time.time() - panel.INIT_DATA_MAX_AGE - 60
    assert (await client.get("/admin/api/overview", headers=auth(auth_date=day_ago))).status_code == 401


async def test_only_the_administrators_get_in(client, users):
    assert (await client.get("/admin/api/overview", headers=auth(U1))).status_code == 403
    assert (await client.get("/admin/api/users", headers=auth(U1))).status_code == 403
    assert (await client.post("/admin/api/broadcast", json={"text": "hi"}, headers=auth(U1))).status_code == 403
    assert (await client.get("/admin/api/overview", headers=auth(SUPER))).status_code == 200


async def test_the_overview(client, users, session):
    room = await make_room(session, owner_id=U1, number=ROOM, members=(U2, ADMIN), is_closed=True)
    session.add(GameResult(room_id=room.id, sender_id=U1, recipient_id=U2, sent_at=datetime.now()))
    await session.commit()

    data = (await client.get("/admin/api/overview", headers=auth())).json()

    assert data["admin"] == {"user_id": ADMIN, "language": "ru"}
    assert data["stats"]["users"] == 4 and data["stats"]["active"] == 3
    assert data["stats"]["players"] == 1 and data["stats"]["sent"] == 1
    assert data["status"]["database"] == "✅" and data["status"]["redis"] == "✅"
    assert data["broadcast"] is None


async def test_users_are_found_without_their_private_data(client, users, session):
    await make_room(session, owner_id=U1, number=ROOM, members=(U2,))

    for query in ("alice", "@alice_s", "Smith", str(U1)):
        found = (await client.get("/admin/api/users", params={"q": query}, headers=auth())).json()
        assert [u["user_id"] for u in found] == [U1], query
    (alice,) = found
    assert alice["name"] == "Alice Smith" and alice["rooms"] == 1 and alice["active"] is True
    assert "secret" not in json.dumps(found) and "address" not in json.dumps(found)

    everyone = (await client.get("/admin/api/users", headers=auth())).json()
    assert {u["user_id"] for u in everyone} == {ADMIN, SUPER, U1, U2}
    boris = next(u for u in everyone if u["user_id"] == U2)
    assert boris["active"] is False
    nobody = (await client.get("/admin/api/users", params={"q": "%"}, headers=auth())).json()
    assert nobody == [], "a % in the query is not a wildcard"


async def test_rooms_show_their_state_without_the_pairs(client, users, session):
    room = await make_room(session, owner_id=U1, number=ROOM, name="Office", members=(U2, ADMIN),
                           owner_plays=False, wishes={U2: "a secret wish"})
    await make_room(session, owner_id=ADMIN, number=ROOM + 1, name="Family", members=(U1,))
    draw_at = datetime.now(timezone.utc) + timedelta(days=1)
    TaskScheduler().add_task(job, draw_at, str(ROOM))

    (office,) = (await client.get("/admin/api/rooms", params={"q": "off"}, headers=auth())).json()
    assert office["number"] == ROOM and office["members"] == 2 and office["owner_plays"] is False
    assert office["owner"]["name"] == "Alice Smith" and office["drawn"] is False
    assert abs(datetime.fromisoformat(office["draw_at"]) - draw_at) < timedelta(seconds=1)
    assert "secret wish" not in json.dumps(office)

    (by_number,) = (await client.get("/admin/api/rooms", params={"q": f"#{ROOM + 1}"}, headers=auth())).json()
    assert by_number["name"] == "Family" and by_number["draw_at"] is None

    session.add(GameResult(room_id=room.id, sender_id=U2, recipient_id=ADMIN, received_at=datetime.now()))
    await session.commit()
    (office,) = (await client.get("/admin/api/rooms", params={"q": str(ROOM)}, headers=auth())).json()
    assert office["drawn"] is True and office["pairs"] == 1 and office["received"] == 1
    assert "sender" not in json.dumps(office) and str(U2) not in json.dumps(office)


@pytest.mark.parametrize("kind", ["users", "rooms"])
@pytest.mark.parametrize("query", ["5000000000", "9" * 30, "²"])
async def test_a_number_no_column_can_hold_finds_nothing(client, users, kind, query):
    response = await client.get(f"/admin/api/{kind}", params={"q": query}, headers=auth())
    assert response.status_code == 200 and response.json() == []


def test_a_search_number_fits_its_column():
    """SQLite takes any 64-bit number, PostgreSQL refuses one larger than the INTEGER of rooms.number."""
    assert admin_search._number("2147483647", admin_search.MAX_ROOM_NUMBER) == 2147483647
    assert admin_search._number("2147483648", admin_search.MAX_ROOM_NUMBER) is None
    assert admin_search._number("5000000000", admin_search.MAX_USER_ID) == 5000000000


async def test_a_broadcast_from_the_panel(client, users, tg):
    response = await client.post("/admin/api/broadcast", json={"text": "  Hi <all> & merry  "}, headers=auth())
    assert response.json() == {"total": 3}
    await asyncio.gather(*broadcast.tasks)

    assert tg.last_text(U1) == "Hi &lt;all&gt; &amp; merry", "sent as plain text"
    assert "Рассылка завершена" in tg.last_text(ADMIN) and "Доставлено: 3" in tg.last_text(ADMIN)


async def test_one_broadcast_at_a_time(client, users):
    get_redis_client().hset(broadcast.STATE_KEY, mapping={"status": broadcast.RUNNING, "total": 5})

    again = await client.post("/admin/api/broadcast", json={"text": "twice"}, headers=auth())

    assert again.status_code == 409 and again.json()["detail"] == "running"
    overview = (await client.get("/admin/api/overview", headers=auth())).json()
    assert overview["broadcast"]["total"] == 5 and overview["broadcast"]["left"] == 0


async def test_a_broadcast_text_is_checked(client, users):
    empty = await client.post("/admin/api/broadcast", json={"text": "   "}, headers=auth())
    long = await client.post("/admin/api/broadcast", json={"text": "<" * 1100}, headers=auth())
    assert empty.status_code == 422 and empty.json()["detail"] == "empty"
    assert long.status_code == 422 and long.json()["detail"] == "too_long", "escaped, it is over 4096"


async def test_the_broadcast_is_stopped_from_the_panel(client, users):
    assert (await client.post("/admin/api/broadcast/stop", headers=auth())).json() == {"stopping": False}


async def test_admin_opens_the_panel_in_webhook_mode(tg, session, monkeypatch, users):
    monkeypatch.setattr(runtime, "webhook", True)
    await tg.send(ADMIN, "/admin")
    (button,) = tg.messages(ADMIN)[-1].reply_markup.inline_keyboard[0]
    assert button.web_app.url == "https://santa.example.com/admin"


async def test_in_polling_mode_the_panel_is_explained(tg, session, monkeypatch, users):
    monkeypatch.setattr(runtime, "webhook", False)
    await tg.send(ADMIN, "/admin")
    assert "webhook" in tg.last_text(ADMIN)


def menu(tg, user_id):
    """The buttons of the last message: (callback data or the address of the Mini App)."""
    return [b.callback_data or b.web_app.url
            for row in tg.messages(user_id)[-1].reply_markup.inline_keyboard for b in row]


async def test_the_main_menu_of_an_administrator_opens_the_panel(tg, session, monkeypatch, users):
    monkeypatch.setattr(runtime, "webhook", True)
    for admin in (ADMIN, SUPER):
        await tg.send(admin, "/start")
        assert menu(tg, admin)[-2:] == ["https://santa.example.com/admin", "menu_about_game"]
    await tg.send(U1, "/start")
    assert menu(tg, U1)[-2:] == ["menu_user_profile", "menu_about_game"], "not for the others"


async def test_no_panel_in_the_menu_in_polling_mode(tg, session, monkeypatch, users):
    monkeypatch.setattr(runtime, "webhook", False)
    await tg.send(ADMIN, "/start")
    assert menu(tg, ADMIN)[-2:] == ["menu_user_profile", "menu_about_game"]


async def test_admin_command_does_not_exist_for_others(tg, session, users):
    await tg.send(U1, "/admin")
    assert not any("webhook" in m.text or "Admin" in m.text for m in tg.messages(U1))
