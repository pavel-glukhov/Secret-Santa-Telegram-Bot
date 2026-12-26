# Настройки

Настройки лежат в файле `.env`. [Мастер запуска](https://pavel-glukhov.github.io/Secret-Santa-Telegram-Bot/setup/) заполнит его за вас и
сможет изменить готовый. Вручную: скопируйте `.env.example` в `.env`; ключ шифрования даёт команда:

```bash
docker compose run --rm --no-deps backend python manage.py generate_key
```

`docker compose up -d` запускает режим webhook. Для polling укажите `COMPOSE_FILE=docker-compose_long_polling.yaml`.

После изменения выполните `docker compose up -d`.

> Не меняйте `ENCRYPT_SECRET_KEY` у работающего бота: сохранённые адреса и телефоны будет не прочитать.

| Категория | Переменная | Описание | По умолчанию | Примечание |
|--|--|--|--|--|
| **Безопасность** | `ENCRYPT_SECRET_KEY` | Base64-кодированный 32-байтовый ключ шифрования данных | ❌ *нет* | Обязательна. `python manage.py generate_key` |
| **Telegram-бот** | `TELEGRAM_TOKEN` | Токен бота от @BotFather | ❌ *нет* | Обязательна |
|  | `TELEGRAM_LOGIN` | Username бота без `@` | ❌ *нет* | Пример: `my_bot_name` |
|  | `TELEGRAM_CHAT_ID` | Chat ID администратора | ❌ *нет* | Алерты о критических ошибках и неудачных бэкапах; пусто — алерты выключены. Этот пользователь также может пользоваться [командами администратора](admin.ru.md). Администратор должен запустить бота (/start). Пример: `999999999` |
|  | `SUPPORT_ACCOUNT` | Контакт поддержки (Telegram) | ❌ *нет* | Показывается на странице «Об игре» |
|  | `TELEGRAM_TEST_SERVER` | `true` — бот работает в [тестовой среде Telegram](https://core.telegram.org/bots/webapps#testing-mini-apps) | `false` | Там отдельные аккаунты и боты: нужен токен тестового бота |
|  | `TELEGRAM_API_SERVER` | Адрес другого сервера Bot API | *(пусто)* | Пусто — `https://api.telegram.org`. Пример для [своего сервера](https://github.com/tdlib/telegram-bot-api): `http://bot-api:8081`; в Docker `localhost` — это сам контейнер |
| **Комнаты** | `ROOM_NUMBER_LENGTH` | Длина номера комнаты | `6` | Допустимо: `5–8` |
|  | `USER_ROOMS_LIMIT` | Максимум открытых комнат на пользователя | `3` |  |
| **PostgreSQL** | `DATABASE_NAME` | Имя базы данных | ❌ *нет* |  |
|  | `DATABASE_USER` | Пользователь БД | ❌ *нет* |  |
|  | `DATABASE_PASSWORD` | Пароль БД | ❌ *нет* | ⚠️ хранить в секрете |
|  | `DATABASE_HOST` | Хост БД | `db` | `db` — Docker, `localhost` — локально |
|  | `DATABASE_PORT` | Порт PostgreSQL | `5432` |  |
|  | `POOL_SIZE` | Постоянных соединений в пуле | `5` |  |
|  | `MAX_OVERFLOW` | Временных соединений сверх пула | `10` |  |
| **Redis** | `REDIS_HOST` | Хост Redis | `redis` | `redis` — Docker, `localhost` — локально |
|  | `REDIS_PORT` | Порт Redis | `6379` |  |
|  | `REDIS_DB` | Номер базы Redis | `0` |  |
|  | `REDIS_PASSWORD` | Пароль Redis | *(пусто)* | Обязательна в Docker: без пароля контейнер Redis не запустится |
|  | `REDIS_LOGLEVEL` | Уровень логов контейнера Redis | `warning` | `debug`, `verbose`, `notice`, `warning` |
|  | `REDIS_MAXMEM` | Предел памяти контейнера Redis | `300mb` | При нехватке Redis отказывает в записи, но не удаляет жеребьёвки |
| **Webhook и HTTPS** | `DOMAIN_NAME` | Домен для webhook (без http/https) | ❌ *нет* | Обязательна для webhook |
|  | `WEBHOOK_SECRET` | Секрет, который Telegram передаёт с каждым запросом webhook | *(пусто)* | Необязательна. 1–256 символов `A-Z a-z 0-9 _ -`; если задана, запросы без неё отклоняются |
|  | `EMAIL` | Email для SSL-сертификатов | ❌ *нет* | Обязательна для webhook |
| **Логи и мониторинг** | `LOG_LEVEL` | Уровень логов бота | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` |
|  | `LOG_FORMAT` | `json` или `text` | `json` | `text` удобнее читать в терминале |
|  | `METRICS_ENABLED` | `true` — включить `/metrics` и `/health` для [мониторинга](admin.ru.md#мониторинг) | `false` |  |
|  | `METRICS_PORT` | Их порт внутри сети Docker | `9464` |  |
| **Система** | `SERVER_TIMEZONE` | Часовой пояс сервера | `UTC` | Пример: `Asia/Almaty` |
|  | `BACKUP_ROOT` | Папка на этом компьютере для [бэкапов](backups.ru.md) | `./backups` | Пример: `D:/backups/santa` |
|  | `BACKUP_EXTRA_ROOT` | Вторая папка для бэкапов | *(пусто)* |  |
|  | `BACKUP_KEEP_DAYS` | Сколько дней хранить бэкапы, `0` — всегда | `7` |  |
|  | `COMPOSE_FILE` | Compose-файл для `docker compose` | `docker-compose.yaml` | Например, `docker-compose_long_polling.yaml` для polling |
