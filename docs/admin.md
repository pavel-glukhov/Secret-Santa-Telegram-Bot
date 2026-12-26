# Administration

Administrators are the user from `TELEGRAM_CHAT_ID` and those you add. The user must have started the bot first:

```bash
docker compose exec backend python manage.py set_superuser <telegram_user_id>
docker compose exec backend python manage.py remove_superuser <telegram_user_id>
```

| Command in the bot | What it does |
|--|--|
| `/admin` | opens the admin panel (webhook mode only) |
| `/stats` | numbers of users, rooms, draws and donations |
| `/status` | the state of the bot, the next draws |
| `/broadcast` | a message to all users, sent after a preview |
| `/refund <charge id>` | returns a donation in Telegram Stars |

For the bot to post invitation cards in groups, allow it to join them: `/setjoingroups` in
[@BotFather](https://t.me/BotFather).

## Admin panel

Opens with `/admin` or with the button in the administrator's main menu. There you can:

- find a user or a room, block a user;
- set, move or cancel a draw, close or reopen a room;
- send a broadcast, refund a donation;
- see the charts and the log of what administrators did;
- change the settings of the bot.

Addresses, phone numbers, wishes and who drew whom are not shown.

## Protection of rooms

After 5 wrong room numbers or PINs a user has to wait for an hour. This works in all rooms.

Room owners can also set a **PIN** of 4 to 8 digits. This is off by default, turn it on in the panel: "Settings" →
"Entering rooms". The number of attempts and the pause are changed there too.

An invitation link, a QR code and a card in a group let people in without the PIN, so they should not be posted in
public. If a link got to the wrong people, the owner changes the PIN: the old link will ask for it.

If you turn PINs off, the ones already set keep working until the owners remove them.

## Deleting old addresses

In the settings of the panel choose after how many days the addresses and phone numbers of users without open rooms are
deleted. `0`, the default, means never. The users get a notice.

## If something is wrong

```bash
docker compose ps                 # healthy or unhealthy
docker compose logs -f backend    # the reason
```

- **The bot does not start.** The log names what is unavailable: PostgreSQL, Redis or Telegram, and which setting to check.
- **The log says another instance is running.** Only one bot may work with one Redis: stop the second one.
- **The bot was off at the draw time.** The draw takes place after the start, nothing has to be done.

Critical errors and failed backups are sent to `TELEGRAM_CHAT_ID`.

## Logs

One line of JSON for each record. `LOG_FORMAT=text` gives plain text, `LOG_LEVEL=DEBUG` more details. The logs have no
bot token, addresses or wishes, but they have the Telegram IDs of users.

## Monitoring

Optional. With `METRICS_ENABLED=true` in `.env` the bot serves metrics for Prometheus at `backend:9464/metrics` and its
state at `backend:9464/health`, the backups at `backup:9464/metrics`. The port is open only inside the Docker network
`secret-santa-telegram-bot_default`, connect your Prometheus to it.

Ready examples are in [deploy/monitoring](../deploy/monitoring): the settings of Prometheus, the alerts, sending the logs to Loki.

| Metric | What it shows |
|--|--|
| `santa_service_up{service}` | whether `postgres` and `redis` answer |
| `santa_instance_lock_held` | whether this instance of the bot is the working one |
| `santa_draws_overdue` | draws more than 5 minutes late |
| `santa_draws_total{result}` | draws: `held`, `not_enough_players`, `postponed` |
| `santa_results_undelivered` | Santas who have not got their result |
| `santa_messages_total{result}` | messages sent: `delivered`, `blocked`, `failed` |
| `santa_message_retries_total{reason}` | repeated sends: `flood_limit`, `connection` |
| `santa_update_seconds{type}` | how long updates of Telegram are handled |
| `santa_unhandled_errors_total` | unhandled errors |
| `santa_jobs_total{task,result}`, `santa_jobs_scheduled{task}` | finished and waiting jobs |
| `santa_log_records_total{level}` | log records from `WARNING` up |
| `santa_users{state}`, `santa_rooms{state}` | users and rooms |
| `santa_backup_last_success_timestamp_seconds` | the time of the last full backup |
| `santa_backup_failed{name}` | `1`: this part of the backup failed |
