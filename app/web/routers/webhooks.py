import hmac
import logging

from aiogram import types
from fastapi import APIRouter, Header, HTTPException, Request, Response
from pydantic import ValidationError

from app.bot.loader import bot, dp
from app.core.config.app_config import load_config, webhook_settings

logger = logging.getLogger(__name__)
router = APIRouter()
# the path contains the bot token: other paths are answered 404 by FastAPI
webhook_path = webhook_settings(load_config())['webhook_path']


@router.post(webhook_path)
async def webhook_endpoint(
        request: Request,
        x_telegram_bot_api_secret_token: str | None = Header(default=None)):
    secret = load_config().web.webhook_secret
    if secret and not hmac.compare_digest(x_telegram_bot_api_secret_token or '', secret):
        logger.warning("Webhook request with a wrong secret token")
        raise HTTPException(status_code=403, detail="Forbidden")

    try:
        update = types.Update.model_validate(await request.json(), context={"bot": bot})
    except (ValueError, ValidationError) as e:
        logger.warning("Webhook request with a malformed update")
        raise HTTPException(status_code=400, detail="Malformed update") from e

    await dp.feed_webhook_update(bot, update)
    return Response(status_code=200)
