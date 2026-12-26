# Development

Python 3.12+, aiogram 3, FastAPI, SQLAlchemy 2, Alembic, APScheduler, PostgreSQL, Redis.

## Running without Docker

Start PostgreSQL and Redis yourself, in `.env` set `DATABASE_HOST=localhost` and `REDIS_HOST=localhost`:

```bash
pip install -r requirements.txt
alembic upgrade head
python -m app.runtimes.polling                        # polling
uvicorn app.runtimes.webhook:create_app --factory     # or webhook, one worker
```

The webhook is registered at the start. To try it on your computer, use a tunnel such as `ngrok` and put its address
into `DOMAIN_NAME`.

## Checks

```bash
pip install -r requirements-dev.txt
python scripts/check.py                  # everything
python scripts/check.py --fast           # without the tests
python scripts/check.py --install-hook   # before every git push
```

The tests need no PostgreSQL, Redis or Telegram. These need Docker:

```bash
python scripts/postgres_tests.py    # the tests and the migrations on PostgreSQL
python scripts/backup_test.py       # backups and restoring
python scripts/e2e.py setup && python scripts/e2e.py run    # a whole game, see e2e/README.md
```

More: [end-to-end tests](../e2e/README.md), [local CI](../ci/README.md).

## Where the code is

| Folder | What |
|--|--|
| `app/core` | the database, Redis, the scheduler, the draw |
| `app/services` | the rules shared by the bot and the admin panel |
| `app/bot` | Telegram: handlers, menus, messages |
| `app/web` | the webhook and the admin panel |
| `app/runtimes` | the start of the bot |
| `deploy` | the backup container, Caddy, examples for monitoring |

- Texts of the bot: change all four `app/bot/languages/dicts/*.json`, then run `python scripts/translations.py`.
- `.env.example` or [settings](settings.md) changed: run `python scripts/setup_page.py`.
- Do not move the functions the scheduler calls (`send_result_of_game`, the reminders): Redis keeps their address.
