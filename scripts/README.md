# Backups

Scripts for cron that back up PostgreSQL and Redis, copy the backups to
Google Drive and send a Telegram message to `TELEGRAM_CHAT_ID` when a step
fails. Local copies older than `BACKUP_KEEP_DAYS` (7 by default) are removed.

What is where:

| Storage    | Contents                                                       |
|------------|----------------------------------------------------------------|
| PostgreSQL | users, rooms, wishes, draw results, messages                   |
| Redis      | scheduled draws (APScheduler jobs), FSM states, broadcasts     |

Redis runs with AOF (`--appendonly yes`): after a crash at most about one
second of changes is lost. The daily snapshot protects against the loss of
the server or of the volume.

`setup.sh` creates the folders and installs the cron jobs:

```bash
0 0 * * * /bin/bash /opt/secret-santa-bot/scripts/db_backup.sh >> /var/backups/secret-santa-bot/postgres_history.log 2>&1
30 0 * * * /bin/bash /opt/secret-santa-bot/scripts/redis_backup.sh >> /var/backups/secret-santa-bot/redis_history.log 2>&1
30 1 * * * /bin/bash /opt/secret-santa-bot/scripts/rclone_sync.sh >> /var/backups/secret-santa-bot/sync_history.log 2>&1
```

The scripts address the services by their compose names (`db`, `redis`)
through `docker compose`, so they work whatever the project name is. When the
bot runs with another compose file, set it in `.env`, e.g.
`COMPOSE_FILE=docker-compose_long_polling.yaml`.

## Restore

Stop the bot first, so that it does not write while the data is restored:

```bash
docker compose stop backend
```

PostgreSQL (the dump drops and recreates the tables):

```bash
gunzip -c /var/backups/secret-santa-bot/postgres/db_backup_YYYYMMDD_HHMMSS.sql.gz \
  | docker compose exec -T db psql -U "$DATABASE_USER" -d "$DATABASE_NAME" -v ON_ERROR_STOP=1
```

Redis (the snapshot replaces all keys; AOF is rebuilt from it):

```bash
docker compose stop redis
gunzip -c /var/backups/secret-santa-bot/redis/redis_YYYYMMDD_HHMMSS.rdb.gz > dump.rdb
docker compose cp dump.rdb redis:/data/dump.rdb
docker compose run --rm --no-deps redis sh -c 'rm -rf /data/appendonlydir'
docker compose start redis
docker compose exec redis redis-cli -a "$REDIS_PASSWORD" --no-auth-warning BGREWRITEAOF
```

Then start the bot: `docker compose start backend`. The draws and
their reminders are restored from PostgreSQL (`rooms.draw_at`) at the start, the
ones scheduled after the snapshot too. The reminders of the gift day set after
the snapshot are lost.

## Upgrading PostgreSQL to a new major version

A major version cannot read the data directory of the previous one. The
compose files use a volume named after the major version
(`postgres_data_18`), so an upgrade starts with an empty database and the old
volume stays untouched. Move the data with a dump:

```bash
scripts/db_backup.sh                 # still on the old version
git pull                             # compose files with the new version
docker compose up -d db              # new, empty database
gunzip -c /var/backups/secret-santa-bot/postgres/db_backup_<latest>.sql.gz \
  | docker compose exec -T db psql -U "$DATABASE_USER" -d "$DATABASE_NAME" -v ON_ERROR_STOP=1
docker compose up -d                 # migrations and the bot
```

When everything works, remove the old volume (`docker volume ls`, then
`docker volume rm <project>_postgres_data`).
