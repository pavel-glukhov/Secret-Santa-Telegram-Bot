# Secret Santa Telegram Bot

[![en](https://img.shields.io/badge/lang-en-green.svg)](README.md)
[![ru](https://img.shields.io/badge/lang-ru-yellow.svg)](README.ru.md)

A Telegram bot for the Secret Santa game: create a room, invite friends, collect wishes and hold the draw.

Languages: Russian, English, Kazakh, Ukrainian.

**Current version: 0.10.1**

## Features

- Rooms with a budget and a draw day; gifts are sent by post or handed over in person
- Invitations by number, link, QR code or a card in a group
- Exclusions: a couple, for example, will not draw each other
- Reminders about wishes, the draw and the gifts
- Anonymous chat between a Santa and the recipient
- Marks "sent" and "received", the tracking number of a parcel
- A new game with the same players, without last year's pairs
- An admin panel inside Telegram
- Daily backups; addresses and phone numbers are encrypted

## Getting started

You need [Docker](https://docs.docker.com/get-started/get-docker/) and a bot token from [@BotFather](https://t.me/BotFather).

1. Download the bot:

   ```bash
   git clone https://github.com/pavel-glukhov/Secret-Santa-Telegram-Bot
   cd Secret-Santa-Telegram-Bot
   ```

2. Open the [setup page](https://pavel-glukhov.github.io/Secret-Santa-Telegram-Bot/setup/), answer its questions and put
   the finished `.env` into the folder of the bot. The page works in your browser and sends nothing anywhere.

3. Start it:

   ```bash
   docker compose up -d --build
   ```

The bot works in one of two modes, the setup page asks which one:

| Mode | What it needs | Admin panel |
|--|--|--|
| Polling | nothing, runs on any computer | no |
| Webhook | a domain, open ports 80 and 443 | yes |

To fill in `.env` by hand, see [Settings](docs/settings.md).

## Everyday commands

```bash
docker compose ps                         # is everything healthy
docker compose logs -f backend            # what the bot is doing
docker compose exec backup backup run     # make a backup now
git pull && docker compose up -d --build  # update
```

Backups are made every day into the folder `backups`. Keep `ENCRYPT_SECRET_KEY` from `.env` in a separate place: without
it the addresses and phone numbers in a backup cannot be read.

## Documentation

- [Settings](docs/settings.md): all variables of `.env`
- [Backups](docs/backups.md): Google Drive and other storages, restoring
- [Administration](docs/admin.md): commands, the admin panel, PIN codes, logs, monitoring
- [Development](docs/development.md): running without Docker, tests, the structure of the code
- [Changelog](CHANGELOG.md)
