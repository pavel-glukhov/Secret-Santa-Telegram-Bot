# End-to-end tests

The bot runs as in production — its Docker image, polling, migrations, the
scheduler, the instance lock and the healthcheck — with its own PostgreSQL and
Redis (compose project `santa-e2e`; the data of the real bot is not touched).
Telegram is replaced by an emulator of the Bot API (`telegram_server.py`), and
the tests act for the users through it.

```bash
pip install -r requirements-dev.txt
python scripts/e2e.py setup              # .env.e2e with generated passwords (once)
python scripts/e2e.py run                # a clean stack, then every scenario (~5 min)
python scripts/e2e.py run -m "not slow"  # without the Redis outage (~3 min)
python scripts/e2e.py logs               # the bot log
python scripts/e2e.py down -v            # stop and delete the e2e data
```

## The emulator

It answers like Telegram where the bot depends on it:

- a user who never pressed /start, or blocked the bot: 403;
- text over 4096 characters, callback_data over 64 bytes, broken HTML: 400;
- editing a message to the same content: 400 "message is not modified";
- a callback query answered twice, a button the shown message does not have: refused;
- more than 30 messages a second in all, or a burst of 5 to one chat: 429 with `retry_after`;
- a test can make the next calls of a method fail (`driver.fail_next`: 429, 403, 400...);
- group chats (a message from a user in a group).

`e2e/driver.py`: users that write and press buttons (by text or callback
data, in any shown message, as a person can scroll up), and access to the
database, Redis and the bot container. `run_job` runs a scheduler job now in
the bot container, so the tests do not wait for the draw time.

## Before a release: a smoke test in the real Telegram

The emulator cannot prove that Telegram itself accepts everything. Telegram no
longer gives accounts for the test numbers `99966XYYYY`, so this pass is
manual: 3–5 real accounts (or accounts in Telegram's test environment
registered in the official apps), about 10 minutes.

1. Each account: /start, choose a language, fill in the profile.
2. The owner creates a room (by post), the others join by the invitation link.
3. The owner: members list (✅/⚠️), "Remind those not ready", an exclusion.
4. The owner schedules the draw for the nearest time range and waits for it.
5. Every player gets the recipient; nobody of the excluded pair drew the other.
6. A message to the Santa and the reply; gift sent, received, "Thank you, Santa!".
7. The owner reveals the Santas (the name is under a spoiler), then "Play again".
8. The administrator: /stats, /broadcast to the players.
