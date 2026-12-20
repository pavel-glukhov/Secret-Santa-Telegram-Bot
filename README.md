## Secret Santa Telegram Bot
[![en](https://img.shields.io/badge/lang-en-green.svg)](https://github.com/pavel-glukhov/Secret-Santa-Telegram-Bot/blob/main/README.md)
[![ru](https://img.shields.io/badge/lang-ru-yelow.svg)](https://github.com/pavel-glukhov/Secret-Santa-Telegram-Bot/blob/main/README.ru.md)

## Description
A bot for organizing a Secret Santa game via Telegram. It allows participants to easily conduct the draw, exchange wishes, and receive results. The bot also allows anonymous communication between the gift recipient and the Secret Santa.

Supports 4 languages:
- RU
- ENG
- KAZ
- UK

### Current version: 0.5.0

---
## Changelog

**v 0.6.0 (in development)**
* Delivery mode of a room: gifts are sent by post or handed over in person;
  chosen when the room is created, changeable in the settings until the draw.
  Address and phone are asked for only when gifts are sent by post.
* Members are told when the draw is scheduled or moved; a day before the draw
  the players who have not filled in everything get a reminder, the owner
  gets a summary "X of Y are ready".
* Gift day: the owner picks the day the gifts are given; it is shown in the
  room and in the draw result, every Santa is reminded two days before.
* Owner tools: notices when someone joins or leaves the room, readiness marks
  in the member list, removing a player before the draw.
* After the draw players mark the gift as sent and received, the owner sees
  the progress and reveals the Santas (once, manually).
* "Play again": after the draw the owner creates a new room with the same
  budget and delivery mode, the former members get an invitation.
* Admin commands `/stats` and `/broadcast`.
* Draws missed while the bot was down run when it starts again.
* All texts rewritten in the 4 languages.

**v 0.5.0**
* FSM states are stored in Redis: dialogs survive restarts and deploys.
* All dialogs reviewed: answers are validated and trimmed, "Back" on every
  step, menus end unfinished dialogs, the bot reports when access to a room
  was lost during a dialog.
* Draw: a job run twice no longer makes a second draw, results are stored in
  one transaction, a finished room cannot be reactivated or scheduled again.
* Anonymous chat reports undelivered messages; usernames follow Telegram.
* Translations are cached in memory; new texts in all 4 languages.
* Alerts on critical errors to the administrator, working backup scripts,
  Redis with AOF.
* Docker: Python 3.14, PostgreSQL 18, Redis 8.12, Caddy 2.11; the broken
  Nginx setup removed (Caddy handles HTTPS).
* Local checks and tests: `python scripts/check.py`.

**v 0.4.3**
- Updated dialogues
- Added 'invite friend' button in room's menu
- Fixed some bugs`

**v 0.4.2**
* Application startup logic reworked and separated from runtime logic.
  - Added independent runtimes for different deployment scenarios:
    - Polling runtime — for local development and testing.
    - Webhook runtime — for production with HTTPS.

**v 0.4.1**
* Ability to join a room using a URL.
* Dialogues updated.
* Application logic fixed.

**v 0.4.0**
* All ORM queries rewritten to async.
* Interface-related bugs fixed.

**v 0.3.0**
* Interactive calendar added for draw scheduling.
* Random result-sending time selection implemented.
* Various bugs fixed.

**v 0.2.2**
* Fixed message sending bugs.
* SQL queries optimized.

**v 0.2.1**
* Fixed bug with retrieving player wishes.
* Language dictionaries updated.

**v 0.2.0**
* Migration from Aiogram 2 to 3.
* SQLAlchemy replaced Tortoise ORM.
* Multi-language support added.

**v 0.1.0**
* Beta release.

---

Diagram: https://miro.com/app/board/uXjVNxWmMtE=/?share_link_id=603886678614

## Stack

- Python 3.14 (Docker image; 3.12+ locally)
- Aiogram 3
- FastAPI
- SQLAlchemy 2
- Alembic
- PostgreSQL 18
- Redis 8

## Features

### 1. Creating personal rooms

- Anyone can create a room for an unlimited number of people.
    - When creating, you need to specify:
        - **Room name**
        - **Budget for your group of players**
        - **How the gifts are given**: sent by post or handed over in person
        - **Your gift wishes**

```
The USER_ROOMS_LIMIT environment variable sets the limit on the number of rooms one player can manage.
```

```
When a room is created, a random unique number is generated, its length is set by the ROOM_NUMBER_LENGTH parameter.
```

### 2. Joining an existing room by room ID or invitation link

### 3. Managing your profile

- The bot allows you to enter and change the following data:
    - **First and Last Name**
    - **Home Address**
    - **Phone Number**
    - **Time Zone**
    - **Change Language**
    - **Full deletion of entered data is allowed**

```
Address and phone number are encrypted in the database using the Fernet algorithm for security.
They are needed only in rooms where gifts are sent by post.
```

### 4. Room management

- Room management menu for regular users:
    - **Leave room**
    - **Change wishes**
- Room management menu for the owner:
    - **Start game** – allows setting the draw time
        - **Set time zone** – Set time zone for a specific region
    - **Change wishes**
    - **Participant list** – ✅/⚠️ marks show who has filled in everything their Santa needs
        - **Remove a player** – until the draw; the player is told
    - **Invite friend**
    - **Settings**
        - **Change room name**
        - **Change room budget**
        - **Change how the gifts are given** – until the draw
        - **Gift day** – the day the gifts are given, not before the draw
        - **Change owner**
        - **Delete room**

```
The room administrator cannot leave the room until management is transferred to someone else. A room can only be permanently deleted.
```

```
If there are not enough players during the draw, the room can be reactivated.
After a draw the room is closed for good: it cannot be reactivated or scheduled again.
```

### 5. Notifications and reminders

- Members are told the day of the draw when it is scheduled or moved (the exact time stays a surprise).
- A day before the draw the players who have not filled in their wishes, address or phone get a reminder;
  the owner gets a summary "X of Y are ready".
- Two days before the gift day every Santa is reminded about the gift.
- The owner is told when someone joins or leaves the room.

### 6. After the draw

- Every Santa gets the recipient's name, wishes and, when gifts are sent by post, address and phone.
- Players mark the gift as **sent** (or handed over) and **received**; the other side is told.
- The owner sees the progress and can **reveal the Santas**: once, after a confirmation,
  every player learns who their Secret Santa was.

### 7. Communication

After the roles are drawn in the game, two options become available in rooms allowing anonymous communication between
the recipient and the sender through the bot.

- **Send message to Secret Santa**
- **Send message to recipient**

---

## Running the Bot

### Preparation
Create `.env` based on `.env.example`.

## Environment Variables

| Category | Variable | Description                                                | Default Value | Notes                                                                                                                |
|--|----------|------------------------------------------------------------|---------------|----------------------------------------------------------------------------------------------------------------------|
| **Security** | `ENCRYPT_SECRET_KEY` | Base64-encoded 32-byte secret key used for data encryption | ❌ *none* | Required. Generate via `python manage.py generate_key`                                                               |
| **Telegram Bot** | `TELEGRAM_TOKEN` | Telegram bot token from @BotFather                         | ❌ *none* | Required                                                                                                             |
|  | `TELEGRAM_LOGIN` | Bot username without `@`                                   | ❌ *none* | Example: `my_bot_name`                                                                                               |
|  | `TELEGRAM_CHAT_ID` | Chat ID of administrator                                   | ❌ *none* | alerts on CRITICAL errors of the bot (e.g. it cannot start) and on failed backups; empty turns them off. This user can also use the admin commands. The administrator must have started the bot. Example: `999999999` |
|  | `SUPPORT_ACCOUNT` | Support contact (Telegram username)                        | ❌ *none* | Shown on About page                                                                                                  |
| **Room Configuration** | `ROOM_NUMBER_LENGTH` | Length of generated room ID                                | `6` | Allowed: `5–8`                                                                                                       |
|  | `USER_ROOMS_LIMIT` | Maximum rooms per user                                     | `3` |                                                                                                                      |
| **Database (PostgreSQL)** | `DATABASE_NAME` | PostgreSQL database name                                   | ❌ *none* |                                                                                                                      |
|  | `DATABASE_USER` | Database user                                              | ❌ *none* |                                                                                                                      |
|  | `DATABASE_PASSWORD` | Database password                                          | ❌ *none* | ⚠️ keep secret                                                                                                       |
|  | `DATABASE_HOST` | Database host                                              | `db` | `db` for Docker, `localhost` for local                                                                               |
|  | `DATABASE_PORT` | PostgreSQL port                                            | `5432` |                                                                                                                      |
|  | `POOL_SIZE` | Number of persistent DB connections                        | `5` |                                                                                                                      |
|  | `MAX_OVERFLOW` | Max temporary connections beyond pool                      | `10` |                                                                                                                      |
| **Redis** | `REDIS_HOST` | Redis host                                                 | `redis` | `redis` for Docker, `localhost` for local                                                                            |
|  | `REDIS_PORT` | Redis port                                                 | `6379` |                                                                                                                      |
|  | `REDIS_DB` | Redis database index                                       | `0` |                                                                                                                      |
|  | `REDIS_PASSWORD` | Redis password                                             | *(empty)* | If auth is disabled                                                                                                  |
| **Webhook & HTTPS (Caddy)** | `DOMAIN_NAME` | Domain name for webhook (no http/https)                    | ❌ *none* | Required for webhook                                                                                                 |
|  | `WEBHOOK_SECRET` | Secret Telegram sends with every webhook request | *(empty)* | Optional. 1–256 chars `A-Z a-z 0-9 _ -`; requests without it are rejected when set |
|  | `EMAIL` | Email for SSL certificates                                 | ❌ *none* | Required for webhook                                                                                                 |
| **System** | `SERVER_TIMEZONE` | Server timezone                                            | `Asia/Almaty` |                                                                                                                      |
|  | `BACKUP_ROOT` | local folder for postgres and redis backups                | `/var/backups/secret-santa-bot` |                                                                                                                      |
|  | `BACKUP_KEEP_DAYS` | days the local backups are kept                        | `7` |                                                                                                                      |
|  | `COMPOSE_FILE` | compose file used by `docker compose` and the backup scripts | `docker-compose.yaml` | e.g. `docker-compose_long_polling.yaml` for polling |

### Preparation
When using Docker, run first **setup.sh** to create the necessary directories for the local backup.
Docker compose scripts are written for local backup with backups copied to Google drive. 
To backup to GDrive, you will need to create a service account and receive a token in json format.

### Deployment Modes

The bot supports two independent run modes. Choose the mode depending on traffic level, infrastructure, and whether you have a public HTTPS endpoint.

---

## 🔁 Polling Mode

**Description**
- Uses Telegram long polling
- Does **not** require a public HTTPS endpoint
- Simplest setup
- Best suited for:
  - development
  - low-traffic bots
  - private servers without a domain

**Run locally** (reads `.env` from the project folder)
```bash
python -m app.runtimes.polling
```

**Run with Docker**
```bash
docker compose -f docker-compose_long_polling.yaml up -d
```

**Notes**
- Telegram servers actively poll your bot
- Slightly higher latency compared to webhooks
- Only one polling instance should run at a time

---

## 🌐 Webhook Mode

**Description**
- Uses Telegram webhooks
- Requires a **public HTTPS endpoint**
- Recommended for production
- Lower latency and better scalability

---

### Local Webhook Testing

You can test webhook mode locally using a tunnel (for example, `ngrok`).

```bash
uvicorn app.runtimes.webhook:create_app --reload --env-file .env
```

Then expose the local port and register the webhook with the generated HTTPS URL.

---

## 🚀 Production Deployment (Webhook)

### Requirements
- Public domain name
- Open ports **80** and **443**
- Valid HTTPS certificate

### Runtime Command
```bash
uvicorn app.runtimes.webhook:create_app
```

### Webhook Registration

The webhook can be registered in several ways:

**Automatically**  
The application registers the webhook on startup (recommended).

**Via management command**
```bash
python manage.py register_webhook
```

**Manually via Telegram API**
```text
https://api.telegram.org/bot{telegram_token}/setWebhook?url=https://{domain_name}/bot/{telegram_token}
```

---

## HTTPS & Caddy

In production, the webhook is exposed **through Caddy**.

- Acts as a reverse proxy
- Automatically obtains and renews SSL certificates (Let’s Encrypt)
- Forwards HTTPS traffic to the backend container

Traffic flow:

```
Telegram → HTTPS → Caddy → backend
```

---

## 🐳 Docker Runtimes

| Runtime         | Command                                                 |
|-----------------|---------------------------------------------------------|
| Polling         | `docker compose -f docker-compose_long_polling.yaml up -d` |
| Webhook (Caddy) | `docker compose up -d`                                     |
---

## Docker Installation

Docker **must be installed** before running any deployment mode.

### Install Docker Engine

Follow the official installation guide for your OS:

👉 https://docs.docker.com/engine/install/

After installation, verify:
```bash
docker --version
docker compose version
```

Make sure the Docker daemon is running.

---

## Startup Checks

On startup the bot checks PostgreSQL, Redis and the Telegram Bot API (the token).
If any of them is unavailable, nothing is started: the bot logs one message
listing every unavailable service with its address and exits
(polling: exit code 1; webhook: uvicorn stops with "Application startup failed").

```text
Application startup aborted, unavailable services:
  - PostgreSQL at db:5432, database 'santa': no connection (check DATABASE_* settings ...)
  - Telegram Bot API: TELEGRAM_TOKEN was rejected, take the token from @BotFather
```

---

## Local Checks

All checks (compilation, migrations, the test suite) run locally with one command,
no external CI service is needed:

```bash
pip install -r requirements-dev.txt
python scripts/check.py           # everything
python scripts/check.py --fast    # without the test suite
python scripts/check.py --install-hook   # run the checks before every git push
```

The tests need neither PostgreSQL, Redis nor Telegram: they are emulated in-process.

---

## Data, Backups and Alerts

| Storage    | Contents                                                     |
|------------|--------------------------------------------------------------|
| PostgreSQL | users, rooms, wishes, draw results and gift marks, messages  |
| Redis      | scheduled draws and reminders, FSM states (dialogs in progress), translations |

- FSM states are kept in Redis in production: a restart or a deploy does not
  interrupt the dialogs users are in. Unfinished dialogs expire after 7 days.
- Redis runs with AOF (`--appendonly yes`): after a crash at most about one
  second of changes is lost.
- `scripts/db_backup.sh`, `scripts/redis_backup.sh` and `scripts/rclone_sync.sh`
  back up PostgreSQL and Redis daily (cron, installed by `setup.sh`), keep
  `BACKUP_KEEP_DAYS` days locally and copy the backups to Google Drive.
- Restoring and upgrading PostgreSQL to a new major version:
  [scripts/README.md](scripts/README.md).
- Alerts: CRITICAL errors of the bot (for example, it cannot start) and failed
  backups are sent to `TELEGRAM_CHAT_ID`; the same alert at most once an hour.

---

## Access Rights Management

### Grant Superuser

```bash
python manage.py set_superuser <telegram_user_id>
```

### Remove Superuser

```bash
python manage.py remove_superuser <telegram_user_id>
```

### Admin Commands

Available to the `TELEGRAM_CHAT_ID` user and to the superusers; for everyone else they do not exist.

- `/stats` — users (active, new in 7 days), rooms (open, with a draw), scheduled draws,
  players in draws, gift marks.
- `/broadcast` — a message to every active user: the bot shows a preview and sends it only after
  a confirmation. Sending runs in the background (~20 messages a second), users who blocked the bot
  are marked inactive, the admin gets a report at the end.
