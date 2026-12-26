# Settings

The settings are in the file `.env`. The [setup page](https://pavel-glukhov.github.io/Secret-Santa-Telegram-Bot/setup/) fills it in for you
and can change a finished one. By hand: copy `.env.example` to `.env`; this command gives the encryption key:

```bash
docker compose run --rm --no-deps backend python manage.py generate_key
```

`docker compose up -d` starts webhook mode. For polling set `COMPOSE_FILE=docker-compose_long_polling.yaml`.

After a change run `docker compose up -d`.

> Do not change `ENCRYPT_SECRET_KEY` of a working bot: the saved addresses and phone numbers could not be read.

| Category | Variable | Description | Default | Notes |
|--|--|--|--|--|
| **Security** | `ENCRYPT_SECRET_KEY` | Base64-encoded 32-byte key for data encryption | ❌ *none* | Required. `python manage.py generate_key` |
| **Telegram Bot** | `TELEGRAM_TOKEN` | Bot token from @BotFather | ❌ *none* | Required |
|  | `TELEGRAM_LOGIN` | Bot username without `@` | ❌ *none* | Example: `my_bot_name` |
|  | `TELEGRAM_CHAT_ID` | Administrator's chat ID | ❌ *none* | Alerts on CRITICAL errors and failed backups; empty turns them off. This user can also use the [admin commands](admin.md). The administrator must have started the bot. Example: `999999999` |
|  | `SUPPORT_ACCOUNT` | Support contact (Telegram username) | ❌ *none* | Shown on the About page |
|  | `TELEGRAM_TEST_SERVER` | `true`: the bot works in [Telegram's test environment](https://core.telegram.org/bots/webapps#testing-mini-apps) | `false` | It has accounts and bots of its own: a token of a test bot is needed |
|  | `TELEGRAM_API_SERVER` | Address of another Bot API server | *(empty)* | Empty: `https://api.telegram.org`. Example for [a server of your own](https://github.com/tdlib/telegram-bot-api): `http://bot-api:8081`; in Docker `localhost` is the container itself |
| **Rooms** | `ROOM_NUMBER_LENGTH` | Length of the room number | `6` | Allowed: `5–8` |
|  | `USER_ROOMS_LIMIT` | Maximum open rooms per user | `3` |  |
| **PostgreSQL** | `DATABASE_NAME` | Database name | ❌ *none* |  |
|  | `DATABASE_USER` | Database user | ❌ *none* |  |
|  | `DATABASE_PASSWORD` | Database password | ❌ *none* | ⚠️ keep secret |
|  | `DATABASE_HOST` | Database host | `db` | `db` for Docker, `localhost` locally |
|  | `DATABASE_PORT` | PostgreSQL port | `5432` |  |
|  | `POOL_SIZE` | Persistent DB connections | `5` |  |
|  | `MAX_OVERFLOW` | Temporary connections beyond the pool | `10` |  |
| **Redis** | `REDIS_HOST` | Redis host | `redis` | `redis` for Docker, `localhost` locally |
|  | `REDIS_PORT` | Redis port | `6379` |  |
|  | `REDIS_DB` | Redis database index | `0` |  |
|  | `REDIS_PASSWORD` | Redis password | *(empty)* | Required in Docker: the Redis container does not start without it |
|  | `REDIS_LOGLEVEL` | Log level of the Redis container | `warning` | `debug`, `verbose`, `notice`, `warning` |
|  | `REDIS_MAXMEM` | Memory limit of the Redis container | `300mb` | When it is reached, Redis refuses to write, it does not delete the draws |
| **Webhook & HTTPS** | `DOMAIN_NAME` | Domain for the webhook (no http/https) | ❌ *none* | Required for webhook |
|  | `WEBHOOK_SECRET` | Secret Telegram sends with every webhook request | *(empty)* | Optional. 1–256 chars `A-Z a-z 0-9 _ -`; requests without it are rejected when set |
|  | `EMAIL` | Email for SSL certificates | ❌ *none* | Required for webhook |
| **Logs and monitoring** | `LOG_LEVEL` | Log level of the bot | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` |
|  | `LOG_FORMAT` | `json` or `text` | `json` | `text` is easier to read in a terminal |
|  | `METRICS_ENABLED` | `true` turns on `/metrics` and `/health` for the [monitoring](admin.md#monitoring) | `false` |  |
|  | `METRICS_PORT` | Their port inside the Docker network | `9464` |  |
| **System** | `SERVER_TIMEZONE` | Server time zone | `UTC` | Example: `Asia/Almaty` |
|  | `BACKUP_ROOT` | Folder of this computer for the [backups](backups.md) | `./backups` | Example: `D:/backups/santa` |
|  | `BACKUP_EXTRA_ROOT` | A second folder for the backups | *(empty)* |  |
|  | `BACKUP_KEEP_DAYS` | Days the backups are kept, `0`: forever | `7` |  |
|  | `COMPOSE_FILE` | Compose file used by `docker compose` | `docker-compose.yaml` | e.g. `docker-compose_long_polling.yaml` for polling |
