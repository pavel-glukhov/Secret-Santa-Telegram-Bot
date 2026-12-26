import logging
from contextlib import asynccontextmanager

from aiogram.exceptions import TelegramAPIError
from fastapi import FastAPI

from app.bot.communication.broadcast import cancel_broadcast
from app.bot.loader import bot
from app.runtimes import monitoring
from app.runtimes.startup import (StartupError, close_storage, init_application,
                               stop_scheduler, use_redis_storage)
from app.core import runtime
from app.core.config.app_config import load_config, webhook_settings
from app.web.register_routers import register_fastapi_routers

logger = logging.getLogger(__name__)


async def setup_webhook(config) -> None:
    """Point the Telegram webhook to this server."""
    webhook_url = webhook_settings(config).get('webhook_url')
    if not webhook_url:
        raise ValueError("Webhook URL is missing in configuration")
    # always set: Telegram does not return the secret token to compare with
    await bot.set_webhook(url=webhook_url, secret_token=config.web.webhook_secret)
    logger.info(f"Webhook set to https://{config.web.domain_name}/bot/<token>")


async def on_startup():
    """
    A failure here makes uvicorn stop with "Application startup failed",
    instead of serving a webhook nobody handles.
    """
    config = load_config()
    runtime.webhook = True
    try:
        await init_application(config)
        use_redis_storage(config)
        await setup_webhook(config)
    except StartupError as e:
        logger.critical(str(e))
        await _close_after_failed_startup()
        raise
    except TelegramAPIError as e:
        logger.critical(f"Application startup aborted: the webhook could not be set: {e}")
        await _close_after_failed_startup()
        raise
    logger.info("Application started successfully")


async def _close_after_failed_startup() -> None:
    # uvicorn does not run the shutdown handlers when the startup failed
    await monitoring.stop()
    await cancel_broadcast()
    stop_scheduler()
    await bot.session.close()


async def on_shutdown():
    # before the lock is freed: another instance may resume it at once
    await monitoring.stop()
    await cancel_broadcast()
    stop_scheduler()
    await close_storage()
    await bot.session.close()
    logger.info("Application shutdown completed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown of the application (Starlette 1.0 has no startup/shutdown handlers)."""
    await on_startup()
    try:
        yield
    finally:
        await on_shutdown()


def configure_fastapi() -> FastAPI:
    app = FastAPI(debug=False, docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    register_fastapi_routers(app)
    return app


def create_app() -> FastAPI:
    return configure_fastapi()
