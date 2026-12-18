"""Webhook endpoint of the FastAPI runtime."""
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.bot.loader import dp
from app.core.config.app_config import load_config
from app.web.register_routers import register_fastapi_routers

UPDATE = {"update_id": 1, "message": {
    "message_id": 1, "date": 0, "chat": {"id": 1, "type": "private"},
    "from": {"id": 1, "is_bot": False, "first_name": "A"}, "text": "/start"}}


@pytest.fixture
def client(monkeypatch):
    feed = AsyncMock()
    monkeypatch.setattr(dp, "feed_webhook_update", feed)
    app = FastAPI()
    register_fastapi_routers(app)
    with TestClient(app, raise_server_exceptions=False) as c:
        c.feed = feed
        yield c


def test_valid_update_is_fed_to_dispatcher_and_acknowledged(client):
    response = client.post(f"/bot/{load_config().bot.token}", json=UPDATE)
    assert response.status_code == 200
    assert client.feed.await_count == 1


def test_wrong_path_is_rejected(client):
    response = client.post("/bot/123:wrong", json=UPDATE)
    assert response.status_code in (403, 404)
    assert client.feed.await_count == 0
