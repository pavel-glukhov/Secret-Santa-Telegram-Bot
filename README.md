# Secret Santa Telegram Bot

[![en](https://img.shields.io/badge/lang-en-green.svg)](README.md)
[![ru](https://img.shields.io/badge/lang-ru-yellow.svg)](README.ru.md)

A Telegram bot for the Secret Santa game. Create a room, invite friends, collect wishes, and the bot holds the draw and
secretly tells everyone whom they give a gift to. It suits friends, families and colleagues, even when everybody lives in
a different city.

Languages: Russian, English, Kazakh, Ukrainian.

**Current version: 0.10.1**

## How a game goes

1. The owner creates a room: a name, a budget, and how the gifts are given, by post or in person.
2. Players join by an invitation and write what they would like to get.
3. The owner sets the day of the draw. The bot picks the exact time itself, it is a surprise.
4. Every Santa gets the name and the wishes of their recipient and, when gifts are sent by post, the address and phone.
5. Players mark the gifts as sent and received and thank their Santa.
6. In the end the owner can reveal who was whose Santa and start a new game.

## Features

**Rooms and invitations**
- Any number of players, one person can own several rooms
- An invitation by the room number, a link or a QR code
- A card in a group chat with the number of players and a button to join, it updates itself
- Protection from guessing the number: a limit of attempts and an optional PIN of the room

**For the owner**
- Play with everybody or only organize the game
- See who has not filled in the wishes or the address yet and remind them with one button
- Exclusions: a couple, for example, will not draw each other
- Remove a player, hand the room over, move the draw
- "Play again": the former players get an invitation, and the pairs are not repeated when possible

**For the players**
- An anonymous chat with your Santa and with your recipient
- The tracking number of a parcel: the recipient gets it without learning who sent it
- Reminders: to fill in the wishes before the draw, to prepare the gift for the gift day, to mark it as received
- Your own language and time zone

**Reliability and personal data**
- Addresses and phone numbers are stored encrypted, you can delete your data at any time
- A draw is not lost if the bot was off or had no connection: it takes place when the bot is back
- If a player blocked the bot and did not get the result, the bot gives it as soon as the player returns
- Daily backups to the computer, Google Drive or another storage

**For the administrator of the bot**
- An admin panel inside Telegram: users, rooms, draws, charts, broadcasts, settings
- Messages about errors and failed backups in a private chat
- Donations in Telegram Stars, metrics for Prometheus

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
