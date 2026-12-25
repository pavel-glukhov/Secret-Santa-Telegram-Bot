# Secret Santa Telegram Bot

[![en](https://img.shields.io/badge/lang-en-green.svg)](https://github.com/pavel-glukhov/Secret-Santa-Telegram-Bot/blob/main/README.md)
[![ru](https://img.shields.io/badge/lang-ru-yelow.svg)](https://github.com/pavel-glukhov/Secret-Santa-Telegram-Bot/blob/main/README.ru.md)

A Telegram bot for the Secret Santa game: create a room, invite friends, collect wishes, hold the draw
and exchange gifts — by post or in person. Santas and recipients can chat anonymously through the bot.

Languages: Russian, English, Kazakh, Ukrainian.

**Current version: 0.9.1**

## Contents

- [Features](#features)
  - [Rooms](#rooms)
  - [Profile](#profile)
  - [Room management](#room-management)
  - [Notifications and reminders](#notifications-and-reminders)
  - [After the draw](#after-the-draw)
  - [Anonymous chat](#anonymous-chat)
- [Stack](#stack)
- [Getting started](#getting-started)
  - [Docker](#docker)
  - [Configuration](#configuration)
  - [Environment variables](#environment-variables)
  - [Backups](#backups)
- [Run modes](#run-modes)
  - [Polling](#polling)
  - [Webhook](#webhook)
  - [HTTPS and Caddy](#https-and-caddy)
  - [Docker compose files](#docker-compose-files)
- [Startup checks](#startup-checks)
- [Health and one instance](#health-and-one-instance)
- [Data, backups and alerts](#data-backups-and-alerts)
- [Administration](#administration)
- [Development](#development)
- [Changelog](#changelog)

---

## Features

The bot works in private chats only, so that nobody's rooms are shown to everybody. In a group it does one
thing: it posts an invitation card when the owner of a room asks for it.

### Rooms

- Anyone can create a room for any number of players. A room has:
  - **a name**
  - **a budget**
  - **a delivery mode**: gifts are sent by post or handed over in person
  - **whether the owner plays**: the owner can only organize the game: they take no part in the draw,
    give and get no gift and write no wishes
  - **the owner's gift wishes** (when the owner plays)
- Players join with the room number or an invitation link and write their wishes.
- `USER_ROOMS_LIMIT` limits the number of open rooms one user can own (finished games do not count);
  `ROOM_NUMBER_LENGTH` sets the length of the random room number.

### Profile

- **First and last name**
- **Home address** and **phone number** — needed only in rooms where gifts are sent by post
- **Time zone**
- **Language**
- **Deleting all the entered data**

Address and phone number are encrypted in the database with Fernet.

### Room management

- Every player:
  - **Change wishes**
  - **Leave the room**
- The owner:
  - **Start the game** — schedule the draw in a calendar (the exact time is random inside the chosen range)
    - **Time zone**
  - **Players** — ✅/⚠️ show who has filled in everything their Santa needs
    - **Remind those not ready** — each ⚠️ player gets a list of what their Santa lacks;
      at most once in 6 hours
    - **Exclusions** — pairs of players who won't draw each other (couples, for example);
      an exclusion that leaves no possible draw is refused
    - **Remove a player** — until the draw; the player is told
  - **Invite a friend** — a link to forward and its **QR code** to show or print
  - **Post in a group** — the owner picks a group and the bot posts a card there: the name, the budget, the number
    of players, the draw day and a button to join. The card updates by itself: the number of players at once, the
    rest within a minute. It shows no names or wishes. Only the owner of the room can post it (not as an anonymous
    administrator); the bot must be allowed to join groups in BotFather (`/setjoingroups`)
  - **Settings**
    - **Room name**
    - **Budget**
    - **Delivery mode** — until the draw
    - **Take part in the draw / Only organize** — until the draw
    - **Gift day** — the day the gifts are given, not before the draw
    - **Hand the room over** to another player
    - **Delete the room**

The owner cannot leave the room until it is handed over to someone else.
If there are not enough players at the draw time, the room is closed and can be activated again.
After a draw the room is closed for good: it cannot be activated or scheduled again.

### Notifications and reminders

- Players learn the day of the draw when it is scheduled or moved (the time stays a surprise).
- A day before the draw the players who have not filled in their wishes, address or phone get a reminder;
  the owner gets a summary "X of Y are ready".
- Two days before the gift day every Santa is reminded about the gift.
- The day after the gift day the players who have not marked their gift as received are asked whether it has come;
  the owner gets their names.
- The owner is told when someone joins or leaves the room.
- A draw missed while the bot was down runs as soon as it is back, an interrupted one goes on. Without a
  connection to Telegram it waits for the connection.

### After the draw

- Every Santa gets the recipient's name and wishes and, when gifts are sent by post, the address and phone.
- Players the bot cannot reach at the draw time (they blocked it or deleted the chat) take no part;
  the owner gets their names, and is told if the exclusions could not be kept without them.
- A result Telegram did not deliver (the player blocked the bot right after the check, 400 "chat not found")
  is not lost: the owner learns whose result did not arrive and sees in the room how many are waiting;
  as soon as the player writes to the bot or presses a button, the result comes, and the owner is told.
- Players mark the gift as **sent** (or handed over) and **received**; the other side is told.
  A mark made by mistake can be taken back.
- When gifts are sent by post, the Santa can add the **tracking number** of the parcel: the recipient gets it
  without learning who the Santa is.
- **Thank you, Santa!** — once the gift is received (or the Santas are revealed) the recipient can thank
  their Santa with one button.
- An owner who only organizes is told the draw is over and how many pairs there are; they do not see
  who drew whom. Handing the room over to a player takes the organizer out of it.
- The owner sees the progress and can **reveal the Santas**: once, after a confirmation,
  every player learns who their Secret Santa was.
- **Play again**: the owner creates a new room with the same name, budget and delivery mode;
  the former players get an invitation (they are not added automatically). Nobody gives to the same person as in
  the last game if it can be avoided; the owner's exclusions matter more. Works until the last room is deleted.

### Anonymous chat

After the draw a player can write to their Santa and to their recipient through the bot without revealing
who they are.

### Support the project

"Support the project" in About (or /donate): a donation of 50, 100, 250 or 500 Telegram Stars. It gives no
extra features. The payment is stored, the administrator (`TELEGRAM_CHAT_ID`) gets a notice with the
charge id, and the Stars are counted in `/stats` and the admin panel. `/paysupport` tells how to ask about a
payment; an administrator refunds one with `/refund <charge id>` (the donor is told). Stars need no payment
provider: nothing is to be set up in BotFather.

---

## Stack

- Python 3.14 (Docker image; 3.12+ locally)
- aiogram 3
- FastAPI (webhook)
- SQLAlchemy 2, Alembic
- PostgreSQL 18
- Redis 8, APScheduler

---

## Getting started

### Docker

Install Docker Engine following the official guide: https://docs.docker.com/engine/install/

```bash
docker --version
docker compose version
```

### Configuration

Create `.env` from `.env.example` and fill it in (see the table below). The encryption key:

```bash
python manage.py generate_key
```

### Environment variables

| Category | Variable | Description | Default | Notes |
|--|--|--|--|--|
| **Security** | `ENCRYPT_SECRET_KEY` | Base64-encoded 32-byte key for data encryption | ❌ *none* | Required. `python manage.py generate_key` |
| **Telegram Bot** | `TELEGRAM_TOKEN` | Bot token from @BotFather | ❌ *none* | Required |
|  | `TELEGRAM_LOGIN` | Bot username without `@` | ❌ *none* | Example: `my_bot_name` |
|  | `TELEGRAM_CHAT_ID` | Administrator's chat ID | ❌ *none* | Alerts on CRITICAL errors and failed backups; empty turns them off. This user can also use the [admin commands](#administration). The administrator must have started the bot. Example: `999999999` |
|  | `SUPPORT_ACCOUNT` | Support contact (Telegram username) | ❌ *none* | Shown on the About page |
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
|  | `REDIS_PASSWORD` | Redis password | *(empty)* | If auth is disabled |
| **Webhook & HTTPS** | `DOMAIN_NAME` | Domain for the webhook (no http/https) | ❌ *none* | Required for webhook |
|  | `WEBHOOK_SECRET` | Secret Telegram sends with every webhook request | *(empty)* | Optional. 1–256 chars `A-Z a-z 0-9 _ -`; requests without it are rejected when set |
|  | `EMAIL` | Email for SSL certificates | ❌ *none* | Required for webhook |
| **System** | `SERVER_TIMEZONE` | Server time zone | `Asia/Almaty` |  |
|  | `BACKUP_ROOT` | Local folder for PostgreSQL and Redis backups | `/var/backups/secret-santa-bot` |  |
|  | `BACKUP_KEEP_DAYS` | Days the local backups are kept | `7` |  |
|  | `COMPOSE_FILE` | Compose file used by `docker compose` and the backup scripts | `docker-compose.yaml` | e.g. `docker-compose_long_polling.yaml` for polling |

### Backups

With Docker, run **setup.sh** first: it creates the backup folders and installs the daily backup cron jobs.
Backups are kept locally and copied to Google Drive; for that you need a Google service account and its JSON key.

```bash
chmod +x setup.sh
./setup.sh
```

---

## Run modes

The bot runs in one of two independent modes.

### Polling

- Telegram long polling, **no public HTTPS endpoint needed**
- The simplest setup: development, small bots, servers without a domain
- Only one instance may run at a time (see [Health and one instance](#health-and-one-instance))

Locally (reads `.env` from the project folder):

```bash
python -m app.runtimes.polling
```

With Docker:

```bash
docker compose -f docker-compose_long_polling.yaml up -d
```

### Webhook

- Telegram webhooks, a **public HTTPS endpoint is required**
- Recommended for production: lower latency, better scalability
- Requirements: a public domain, open ports **80** and **443**

Run:

```bash
uvicorn app.runtimes.webhook:create_app --factory
```

Local testing through a tunnel (for example, `ngrok`): start the app, expose the port and register
the webhook with the HTTPS URL of the tunnel.

```bash
uvicorn app.runtimes.webhook:create_app --factory --reload --env-file .env
```

The webhook is registered:

- **automatically** on startup (recommended);
- with a management command:
  ```bash
  python manage.py register_webhook
  ```
- manually through the Telegram API:
  ```text
  https://api.telegram.org/bot{telegram_token}/setWebhook?url=https://{domain_name}/bot/{telegram_token}
  ```

### HTTPS and Caddy

In production the webhook is exposed through Caddy: a reverse proxy that obtains and renews
Let's Encrypt certificates and forwards HTTPS traffic to the backend.

```
Telegram → HTTPS → Caddy → backend
```

### Docker compose files

| Mode | Command |
|--|--|
| Polling | `docker compose -f docker-compose_long_polling.yaml up -d` |
| Webhook (Caddy) | `docker compose up -d` |

Database migrations are applied by the `migrate` service on every `up`. What the two files share is in
`docker-compose.base.yaml`, it is not started by itself.

---

## Startup checks

On startup the bot checks PostgreSQL, Redis and the Telegram Bot API (the token).
If any of them is unavailable, nothing is started: the bot logs one message listing every unavailable
service with its address and exits (polling: exit code 1; webhook: uvicorn stops with
"Application startup failed").

```text
Application startup aborted, unavailable services:
  - PostgreSQL at db:5432, database 'santa': no connection (check DATABASE_* settings ...)
  - Telegram Bot API: TELEGRAM_TOKEN was rejected, take the token from @BotFather
```

---

## Health and one instance

**One instance.** Only one bot process may work with a Redis database: two schedulers would send every
draw twice. The running bot keeps a lock in Redis (`santa:instance`); a second instance waits up to a
minute for it (the lock of a killed process expires) and stops with a startup error naming the
instance that holds it. Webhook mode: run uvicorn with one worker (the default).

**Healthcheck.** Every 20 seconds the bot checks PostgreSQL, Redis and its lock:

- polling: touches `/tmp/santa-heartbeat`; the compose healthcheck fails when the file is older than
  60 seconds (a service does not answer, or the process hangs);
- webhook: `GET /health` answers `200` or `503`; the compose healthcheck asks it inside the container,
  Caddy does not expose it.

`docker compose ps` shows the backend as `healthy` or `unhealthy`. Docker itself does not restart an
unhealthy container: use the status in your monitoring.

**Sending rate.** Draw results, notifications, reminders and broadcasts go through one limiter:
together they stay at about 20 messages a second (Telegram allows about 30), and a "Too Many Requests"
answer pauses every send.

---

## Data, backups and alerts

| Storage | Contents |
|--|--|
| PostgreSQL | users, rooms, wishes, draw results and gift marks, messages |
| Redis | scheduled draws and reminders, FSM states (dialogs in progress), translations |

- FSM states are kept in Redis: a restart or a deploy does not interrupt the dialogs users are in.
  Unfinished dialogs expire after 7 days.
- Redis runs with AOF (`--appendonly yes`): after a crash at most about one second of changes is lost.
- The time of a draw is kept in PostgreSQL too (`rooms.draw_at`) until its results are sent: a draw interrupted
  by a crash or an outage, or lost with Redis, is found within a minute and goes on. Nobody gets a second recipient.
- `scripts/db_backup.sh`, `scripts/redis_backup.sh` and `scripts/rclone_sync.sh` back up PostgreSQL and
  Redis daily (cron, installed by `setup.sh`), keep `BACKUP_KEEP_DAYS` days locally and copy the backups
  to Google Drive.
- Restoring, and upgrading PostgreSQL to a new major version: [scripts/README.md](scripts/README.md).
- Alerts: CRITICAL errors of the bot (for example, it cannot start) and failed backups are sent to
  `TELEGRAM_CHAT_ID`; the same alert at most once an hour.

---

## Administration

Administrators are the `TELEGRAM_CHAT_ID` user and the superusers.

Superusers are managed from the command line:

```bash
python manage.py set_superuser <telegram_user_id>
python manage.py remove_superuser <telegram_user_id>
```

Bot commands for administrators (for everyone else they do not exist):

- `/stats` — users (active, new in 7 days), rooms (open, with a draw), scheduled draws,
  players in draws, gift marks.
- `/status` — the state of the running bot: version and uptime, PostgreSQL and Redis, which instance holds
  the lock, the scheduler's jobs by kind and the next draws, the broadcast in progress, the Santas
  waiting for their result.
- `/admin` — the admin panel, a Telegram Mini App (webhook mode only: it is served by the bot's web server
  at `https://DOMAIN_NAME/admin`). Statistics and the state of the bot, users and rooms found by id,
  username, number or name (without addresses, phones, wishes or pairs), a broadcast with its progress.
  A room shows its members and what they have not filled in; before the draw it can be set, moved or
  cancelled, and the room closed and reopened (the members are told). A user shows their rooms and can be
  blocked: the bot stops working for them, they get no broadcasts and take no part in draws (an administrator
  cannot be blocked). The donations are listed and can be refunded.
  Charts show the new users, new rooms and draws by day. The log keeps what administrators did (draws, rooms,
  blocks, broadcasts, refunds, settings): who, when and with what.
  In the settings an administrator chooses after how many days old addresses and phones are deleted; `0`, the
  default, means never. Every night (04:00 of the server's time zone) they are deleted for the users who are in no
  open room, whose last game ended and who last changed them longer ago than that; the users are told, their
  names and wishes stay.
  The panel opens only from the button of `/admin` or of an administrator's main menu: every request carries the init data Telegram signs
  with the bot token, and the server checks the signature, its age (24 hours) and that the user is an
  administrator.
- `/refund <charge id>` — refund a donation in Stars (the id is in the donation notice).
- `/broadcast` — a message to every active user: the bot shows a preview and sends it only after
  a confirmation. Sending runs in the background within the common sending rate, users who blocked the bot
  are marked inactive, the administrator gets a report at the end. The broadcast is kept in Redis:
  a restart or a deploy in the middle does not lose it, it goes on from the first user not yet sent to
  (one user may get it twice, nobody is skipped). One broadcast at a time; "Stop the broadcast" ends it.

---

## Development

All checks (compilation, `ruff`, migrations, the test suite with its coverage, the same suite on PostgreSQL, known
vulnerabilities in the dependencies) run locally with one command:

```bash
pip install -r requirements-dev.txt
python scripts/check.py                  # everything
python scripts/check.py --fast           # without the test suites and the vulnerability audit
python scripts/check.py --install-hook   # run the checks before every git push
```

The same checks run on every push to a local Forgejo server, on the Python of the Docker image, see
[ci/README.md](ci/README.md):

```bash
python scripts/ci.py setup       # once
python scripts/ci.py run         # push the current branch to the local CI and wait for the result
```

The tests need neither PostgreSQL, Redis nor Telegram: they are emulated in-process.
The coverage must not fall below 90%.

The same tests on a real PostgreSQL, plus the migrations: applied from scratch, compared with the models, rolled
back. The script starts a temporary server in Docker and removes it at the end:

```bash
python scripts/postgres_tests.py
```

End-to-end tests run the bot in its container with real PostgreSQL and Redis against an emulator of
the Telegram Bot API: a whole game from the first /start to "Play again", flood limits, a blocked
player, a restart, a Redis outage. See [e2e/README.md](e2e/README.md):

```bash
python scripts/e2e.py setup && python scripts/e2e.py run
python scripts/e2e.py load        # many rooms drawing at different times, Telegram errors
python scripts/e2e.py broadcast   # a broadcast to 150 users, the limits of sending
```

Where the code is:

| Folder | What |
|--|--|
| `app/core` | the database, Redis, the scheduler, the draw itself; knows nothing about the bot |
| `app/services` | the rules shared by the bot and the admin panel: a draw scheduled or cancelled, a room closed, a refund |
| `app/bot` | Telegram: `handlers`, `views` (the menu of a room), `keyboards`, `communication` (messages and jobs) |
| `app/web` | the webhook, `/health`, the admin panel |
| `app/runtimes` | the two entry points and the startup |

`tests/unit/test_architecture.py` keeps the layers apart. The functions the scheduler calls (`send_result_of_game`,
the reminders) must stay where they are: Redis keeps their address.

A new text of the bot goes into the four dictionaries `app/bot/languages/dicts/*.json`, then
`python scripts/translations.py` writes the schema. The texts of the admin panel are in
`app/web/admin_app/texts/*.json`.

An API for other services is only planned: [docs/api-plan.ru.md](docs/api-plan.ru.md) (in Russian).

---

## Changelog

**Unreleased**
* Dates look the same everywhere and in every language: `25.12.2026 18:00`. A date typed in this form is
  understood, `2026-12-25 18:00` as before.
* A user whose Telegram language the bot does not know gets English, not Russian.
* The texts about donations address the user as informally as the others (Russian, Ukrainian, Kazakh).
* The bot does not start with a broken language file; before, the language silently disappeared.
* Translations are not copied to Redis any more. The schema of the texts is generated from the dictionary.
* Local CI on Forgejo: `python scripts/ci.py`.
* Code: a layer of services shared by the bot and the admin panel, unused code removed. No migrations, no new
  settings.

**v 0.9.1**
* "Post in a group": an invitation card in a group chat with the number of players and a button to join.
* "Play again" does not repeat the pairs of the last game (migration `b9d1e3f5a7c0`).
* A draw interrupted by a crash or a database outage is held or finished when the bot is back: the time of
  the draw is kept in PostgreSQL (migration `a8c0d2e4f6b9`), the results not sent yet are sent.
* Without a connection to Telegram at the draw time the draw waits for it: the room is no longer closed for lack
  of players.
* An address or a phone that cannot be decrypted no longer leaves the whole room without results: it counts as
  not entered, and its owner is reminded to enter it.
* The owner is told when the exclusions could not be kept with the players in reach at the draw time.

**v 0.9.0**
* An owner who only organizes is shown apart from the players in the list of members and is not counted among
  them in the notices and the admin panel.
* The reminder before the draw warns the owner when fewer than 3 players are left.
* The marks "sent" and "received" can be taken back.
* The tracking number of a parcel, passed to the recipient anonymously.
* The day after the gift day the bot asks about the gifts not marked as received.
* A QR code of the invitation.
* A broken connection to Telegram is retried: a player no longer drops out of the draw and a message is not lost
  because of it.
* A restart in the middle of a broadcast no longer counts the message on the way as not delivered.
* Admin panel: charts by day, a log of the administrators' actions, settings.
* Old addresses and phones are deleted after the number of days an administrator sets (0, the default: never).
* Migrations: the lengths of four old columns are brought in line with the models. Nothing is cut: if a longer
  value exists, the migration stops and names the column.
* Tests on a real PostgreSQL, property-based tests, `ruff` and coverage in `scripts/check.py`.

**v 0.8.0**
* Admin panel, a Telegram Mini App (webhook mode): statistics and the state of the bot, users and
  rooms with search, a broadcast, donations. Opens from the main menu of an administrator or with `/admin`.
* From the panel: set, move or cancel a draw, close and reopen a room, block a user, refund a donation.
* The owner of a room may only organize it, without taking part in the draw.
* A result of the draw that did not arrive is sent again as soon as the player writes to the bot.
* A broadcast survives a restart of the bot and can be stopped.
* Donations in Telegram Stars: `/donate`, `/paysupport`, `/refund`.
* `/status`: the state of the running bot for the administrators.

**v 0.7.1**
* The check before the draw retries a server error of Telegram (5xx): a player is no longer
  left out of the draw because of a single failed request.
* End-to-end scenario of many rooms drawing at different times, run by the bot's own scheduler,
  with rooms where Telegram does not let every message through (`python scripts/e2e.py load`).
* End-to-end scenario of a broadcast to 150 users: the pace of sending, the pause after
  "Too Many Requests", the retries (`python scripts/e2e.py broadcast`).

**v 0.7.0**
* Exclusions: the owner marks pairs of players who won't draw each other (couples, for example).
* "Remind those not ready": the owner reminds the ⚠️ players what their Santa lacks,
  at most once in 6 hours.
* "Thank you, Santa!": the recipient thanks their Santa with one button.
* Finished games do not count toward the room limit.
* After the draw the owner learns which players took no part because the bot could not reach them.
* The bot works in private chats only; in a group it stays silent.
* Healthcheck of the backend in docker compose (`GET /health` in webhook mode); only one bot instance
  works with a Redis database.
* `docker compose stop` shuts the bot down gracefully and frees the lock.
* One limiter for all mass sending; `pip-audit` in the checks.
* End-to-end tests: the bot in its container against a Telegram emulator
  (`TELEGRAM_API_SERVER`, `TELEGRAM_TEST_SERVER`).
* The About text mentions exclusions and thanks.

**v 0.6.1**
* The About text describes the reminders, the gift day and "Play again";
  address and phone are asked for only when gifts are sent by post.
* The bot version is shown at the bottom of About.

**v 0.6.0**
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
* Notifications to many users are really sent at most 20 a second.
* All texts rewritten in the 4 languages.
* Dependencies updated: aiogram 3.34, SQLAlchemy 2.1, FastAPI 0.168 (Starlette 1.x),
  redis 8, uvicorn 0.58; test packages moved to `requirements-dev.txt`.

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
* Updated dialogues.
* Added 'invite friend' button in room's menu.
* Fixed some bugs.

**v 0.4.2**
* Application startup logic reworked and separated from runtime logic:
  polling runtime for local development and testing, webhook runtime for production with HTTPS.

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
