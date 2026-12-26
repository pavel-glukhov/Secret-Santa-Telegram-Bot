# Changelog

**Unreleased**
* A [setup page](https://pavel-glukhov.github.io/Secret-Santa-Telegram-Bot/setup/): it makes `.env` and `backup.json` and gives the
  commands to start and check the bot. It opens an existing `.env` too.
* A short README; the details are in `docs`.

**v 0.10.0**
* The PIN of a room: the owner sets it in the settings when the administrator has turned the feature on. The invitation
  link lets in without the PIN.
* Next to the link, the QR code and the card for a group the bot warns that they let people in automatically.
* A limit of attempts to enter any room: after 5 wrong numbers or PINs, a pause of 1 hour. The administrator changes
  both in the admin panel. Before, room numbers could be guessed without a limit.
* Upgrading: a migration adds two columns; the links given before keep working.

**v 0.9.3**
* Metrics for Prometheus and `/health` with the reason of a failure in both modes, turned on with `METRICS_ENABLED`;
  examples of alerts and of sending the logs to Loki.
* Logs: every record is valid JSON (quotes and tracebacks used to break it), says which user, room or job it belongs
  to, and hides the token. `LOG_LEVEL`, `LOG_FORMAT`; the size of the logs is limited.
* Events that were missing in the logs: a draw set or cancelled, the outcome of sending the results, the reason of a
  failure, an interrupted broadcast and others.
* Without a connection to Redis the bot stood still for up to a minute at a time; now it goes on working and answers
  `/health`.
* The defaults in the table of the variables really work: before, the bot did not start without them.
* Backups are made by a container of their own, `backup`, instead of `setup.sh`, cron and shell scripts. It works on
  Windows too. Destinations: folders of the computer, Google Drive, any storage of rclone; the settings are in
  `config/backup/backup.json`, keys as files or directly.
* Restoring with one command. The former way of restoring Redis gave an empty Redis.
* In polling mode the daily backups from cron failed: they did not find the compose file.
* Old copies are deleted in the cloud as well (`keep_days`).
* Upgrading: delete the three lines of the bot with `crontab -e`. The Google key moves from `config/rclone` to
  `config/backup`.

**v 0.9.2**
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
