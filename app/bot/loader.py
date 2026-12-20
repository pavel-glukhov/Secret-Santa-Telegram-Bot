from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TEST, TelegramAPIServer
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage

from app.core.config.app_config import load_config

config = load_config()


def telegram_session() -> AiohttpSession | None:
    """Another Bot API server or the test environment when configured, else Telegram."""
    if config.bot.api_server:
        return AiohttpSession(api=TelegramAPIServer.from_base(config.bot.api_server))
    if config.bot.test_server:
        return AiohttpSession(api=TEST)
    return None


bot = Bot(
    config.bot.token,
    session=telegram_session(),
    default=DefaultBotProperties(
        parse_mode=ParseMode.HTML))
dp = Dispatcher(storage=MemoryStorage())
