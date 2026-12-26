import logging.config
import os
from dataclasses import dataclass
from functools import lru_cache

import yaml
from sqlalchemy.engine import URL

from app.core.alerts import install_alert_handler

logger = logging.getLogger(__name__)

ROOT_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))


@dataclass()
class WebSettings:
    domain_name: str
    # sent by Telegram in X-Telegram-Bot-Api-Secret-Token; checked when set
    webhook_secret: str | None = None


@dataclass
class LoggingConfig:
    config_file: str
    level: str = 'INFO'
    # json or text
    format: str = 'json'


@dataclass
class MetricsConfig:
    """/metrics and /health on a port of their own, not for the internet."""
    enabled: bool = False
    port: int = 9464


@dataclass
class RoomConfig:
    room_number_length: int
    user_rooms_count: int


@dataclass
class BotConfig:
    token: str
    telegram_login: str
    language_folder: str
    # administrator chat for alerts (CRITICAL log records, failed backups)
    admin_chat_id: str | None = None
    # Telegram's test environment: separate accounts and bots
    test_server: bool = False
    # another Bot API server, e.g. a local Bot API server or the emulator of the e2e tests
    api_server: str | None = None


@dataclass
class DataBaseConfig:
    name: str
    user: str
    password: str
    host: str
    port: str
    pool_size: int
    max_overflow: int

    @property
    def postgres_url(self) -> str:
        # URL.create escapes special characters of the password
        return URL.create(
            drivername='postgresql+asyncpg',
            username=self.user,
            password=self.password,
            host=self.host,
            port=int(self.port) if self.port else None,
            database=self.name,
        ).render_as_string(hide_password=False)


@dataclass
class RedisConfig:
    db: str
    host: str
    port: str
    password: str


@dataclass
class Encryption:
    key: str


@dataclass
class AppConfig:
    bot: BotConfig
    web: WebSettings
    db: DataBaseConfig
    redis: RedisConfig
    room: RoomConfig
    log: LoggingConfig
    metrics: MetricsConfig
    encryption: Encryption
    support_account: str


def _is_on(name: str) -> bool:
    return os.getenv(name, '').strip().lower() in ('1', 'true', 'yes')


@lru_cache
def load_config() -> AppConfig:
    """
    Main configuration of application
    """
    return AppConfig(
        bot=BotConfig(
            token=os.getenv('TELEGRAM_TOKEN'),
            telegram_login=os.getenv('TELEGRAM_LOGIN'),
            language_folder=os.path.join(
                ROOT_PATH, 'app', 'bot', 'languages', 'dicts'
            ),
            admin_chat_id=os.getenv('TELEGRAM_CHAT_ID') or None,
            test_server=_is_on('TELEGRAM_TEST_SERVER'),
            api_server=(os.getenv('TELEGRAM_API_SERVER') or '').rstrip('/') or None,
        ),
        web=WebSettings(
            domain_name=os.getenv('DOMAIN_NAME'),
            webhook_secret=os.getenv('WEBHOOK_SECRET') or None,
        ),
        db=DataBaseConfig(
            name=os.getenv('DATABASE_NAME'),
            user=os.getenv('DATABASE_USER'),
            password=os.getenv('DATABASE_PASSWORD'),
            port=os.getenv('DATABASE_PORT') or '5432',
            host=os.getenv('DATABASE_HOST') or 'db',
            pool_size=int(os.getenv('POOL_SIZE') or 5),
            max_overflow=int(os.getenv('MAX_OVERFLOW') or 10),
        ),
        redis=RedisConfig(
            db=os.getenv('REDIS_DB') or '0',
            host=os.getenv('REDIS_HOST') or 'redis',
            port=os.getenv('REDIS_PORT') or '6379',
            password=os.getenv("REDIS_PASSWORD"),
        ),
        room=RoomConfig(
            room_number_length=int(os.getenv('ROOM_NUMBER_LENGTH') or 6),
            user_rooms_count=int(os.getenv('USER_ROOMS_LIMIT') or 3)
        ),
        log=LoggingConfig(
            config_file='logging.yaml',
            level=(os.getenv('LOG_LEVEL') or 'INFO').upper(),
            format=(os.getenv('LOG_FORMAT') or 'json').lower(),
        ),
        metrics=MetricsConfig(
            enabled=_is_on('METRICS_ENABLED'),
            port=int(os.getenv('METRICS_PORT') or 9464),
        ),
        encryption=Encryption(
            key=os.getenv('ENCRYPT_SECRET_KEY')
        ),
        support_account=os.getenv('SUPPORT_ACCOUNT')

    )


def webhook_settings(config: AppConfig) -> dict:
    webhook_path = f"/bot/{config.bot.token}"
    webhook_url = 'https://' + config.web.domain_name + webhook_path
    return {
        'webhook_path': webhook_path,
        'webhook_url': webhook_url
    }


def setup_logging(config: AppConfig) -> None:
    configuration_file = os.path.join(ROOT_PATH, config.log.config_file)

    with open(configuration_file) as stream:
        logging_cfg = yaml.load(stream, Loader=yaml.FullLoader)

    unknown = []
    if config.log.level in logging.getLevelNamesMapping():
        logging_cfg['loggers']['app']['level'] = config.log.level
    else:
        unknown.append(f'LOG_LEVEL "{config.log.level}"')
    if config.log.format in logging_cfg['formatters']:
        logging_cfg['handlers']['console']['formatter'] = config.log.format
    else:
        unknown.append(f'LOG_FORMAT "{config.log.format}"')

    logging.config.dictConfig(logging_cfg)
    logging.captureWarnings(True)
    for setting in unknown:
        logger.warning(f'{setting} is unknown, the default is used')
    install_alert_handler(config.bot.token, config.bot.admin_chat_id, test_server=config.bot.test_server,
                          api_server=config.bot.api_server)
