# Разработка

Python 3.12+, aiogram 3, FastAPI, SQLAlchemy 2, Alembic, APScheduler, PostgreSQL, Redis.

## Запуск без Docker

Запустите PostgreSQL и Redis сами, в `.env` укажите `DATABASE_HOST=localhost` и `REDIS_HOST=localhost`:

```bash
pip install -r requirements.txt
alembic upgrade head
python -m app.runtimes.polling                        # polling
uvicorn app.runtimes.webhook:create_app --factory     # или webhook, один воркер
```

Webhook регистрируется при запуске. Чтобы проверить его на своём компьютере, используйте туннель, например `ngrok`, и
укажите его адрес в `DOMAIN_NAME`.

## Проверки

```bash
pip install -r requirements-dev.txt
python scripts/check.py                  # все
python scripts/check.py --fast           # без тестов
python scripts/check.py --install-hook   # перед каждым git push
```

Тестам не нужны PostgreSQL, Redis и Telegram. Для этих нужен Docker:

```bash
python scripts/postgres_tests.py    # тесты и миграции на PostgreSQL
python scripts/backup_test.py       # бэкапы и восстановление
python scripts/e2e.py setup && python scripts/e2e.py run    # целая игра, см. e2e/README.md
```

Подробнее (на английском): [сквозные тесты](../e2e/README.md), [локальный CI](../ci/README.md).

## Где что лежит

| Папка | Что |
|--|--|
| `app/core` | база, Redis, планировщик, жеребьёвка |
| `app/services` | правила, общие для бота и админки |
| `app/bot` | Telegram: обработчики, меню, сообщения |
| `app/web` | webhook и админка |
| `app/runtimes` | запуск бота |
| `deploy` | контейнер бэкапов, Caddy, примеры для мониторинга |

- Тексты бота: измените все четыре `app/bot/languages/dicts/*.json` и выполните `python scripts/translations.py`.
- Изменили `.env.example` или [настройки](settings.ru.md): выполните `python scripts/setup_page.py`.
- Не переносите функции, которые вызывает планировщик (`send_result_of_game`, напоминания): их адрес хранится в Redis.
