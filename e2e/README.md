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
- a photo that is not a PNG, a caption over 1024 characters: 400;
- group chats (a message from a user in a group);
- payments in Telegram Stars: an invoice, the pre-checkout query, the payment after
  an "ok" (`User.pay`), a refund of a known charge once.

`e2e/driver.py`: users that write and press buttons (by text or callback
data, in any shown message, as a person can scroll up), and access to the
database, Redis and the bot container. `run_job` runs a scheduler job now in
the bot container, so the tests do not wait for the draw time.

## A draw killed in the middle

`e2e/test_unfinished_draw.py` (part of `run`): a draw that is due but has no job is found
within a minute; the bot is killed with SIGKILL after three results of four. After the
start the fourth is sent, the pairs are the same and nobody gets a result twice.

## Many rooms at once

`e2e/load/test_rooms_load.py` plays several games at the same time: 5 ordinary
rooms of 3 to 10 players (by post and in person, some players in two rooms) and
5 rooms where Telegram does not let every message through. Each owner types a
different draw time, and the bot's own scheduler runs the draws when their time
comes; the test does not start them. In every ordinary room it checks that:

- the members get the draw day when it is set, and the job is stored for the typed minute;
- no room draws before its time, two rooms with the same minute draw both;
- each draw is one circle of all the members, nobody draws themselves;
- every Santa gets exactly one result for the room, with the recipient's name and wish,
  within 90 seconds of the draw time;
- after each draw every recipient writes to the Santa and the Santa answers with
  the Reply button: the text arrives in the right room, the sender's name is not shown.

The problem rooms (the troubles are set after the draw notices, before the draws):

| Room            | What happens                                                    | Expected                                                                                  |
|-----------------|-----------------------------------------------------------------|-------------------------------------------------------------------------------------------|
| `blocked`       | 2 of 6 players blocked the bot, 1 deleted the account (403)     | the other 3 draw; the 3 are marked inactive; the owner gets their names; one of them comes back with /start and sees that the draw was without them |
| `too_few`       | 2 of 4 players blocked the bot                                  | no draw, the room is closed, the owner is told                                            |
| `owner_blocked` | the owner blocked the bot; after the draw a Santa blocks it too | the 4 players draw; the recipient's message to that Santa is reported as not delivered   |
| `send_errors`   | the results meet 429, 502 twice, 403, 400 "chat not found"      | 429 and 502 are retried and delivered; the owner is told whose result did not arrive, it comes once they open the bot, and the owner learns it |
| `check_errors`  | the check before the draw meets 429 and 500                     | both players stay in the draw                                                             |
| `organizer`     | the owner only organizes the room, 3 players                    | the players draw without the owner; the owner is told the draw took place and sees the room as its organizer |

The check before the draw retries a 5xx answer of Telegram as it does a flood
limit: a single 500 does not leave a player out.

At the end the administrator's broadcast reaches every active user exactly once,
under 30 messages a second; a user who blocked the bot is counted and marked
inactive. Telegram errors are allowed only for the users the test made unreachable.

```bash
python scripts/e2e.py load                            # a clean stack, the draws within ~20 min
E2E_LOAD_SPREAD_MIN=720 python scripts/e2e.py load    # the draws spread over 12 hours
```

Settings: `E2E_LOAD_ROOMS` (5 ordinary rooms), `E2E_LOAD_FIRST_MIN` (4: minutes to
the first draw), `E2E_LOAD_SPREAD_MIN` (15), `E2E_LOAD_SEED` (2026: the sizes and
times). The run is written to `e2e/load_last_run.json`: the room sizes, the draw
times, how many seconds after its time each draw's results arrived, what happened
in the problem rooms, the broadcast, the Telegram errors. The scenario needs a
stack of its own, so `test` and `run` leave it out (and `broadcast` too).

## A broadcast to 150 users

`e2e/broadcast/test_broadcast_limits.py` checks the limits of sending. The bot
sends on its own through one limiter, 20 messages a second, so that the answers
to the users' own actions still fit under Telegram's 30. 150 users start the
bot, then the administrator sends a broadcast:

- every active user gets it exactly once, the report counts them right;
- never 30 messages in a second; the k-th message goes at least k intervals of
  the limiter (50 ms) after the first;
- "Too Many Requests: retry after 3" stops the sending for 3 seconds, then the
  message is delivered; a 502 is retried after a pause and delivered;
- 3 users who blocked the bot are counted and marked inactive; a "chat not
  found" is counted as not delivered, the user stays active;
- a user who presses /start during the broadcast is answered at once;
- the emulator never answered 429 for its own limits;
- a second broadcast is interrupted by `docker compose restart backend`: it goes on
  after the restart, everyone gets it, at most one user twice, the report counts
  every user once.

```bash
python scripts/e2e.py broadcast                       # a clean stack, then the broadcast (~5 min)
E2E_BROADCAST_USERS=500 python scripts/e2e.py broadcast
```

The run is written to `e2e/broadcast_last_run.json`.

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
6. A message to the Santa and the reply; a tracking number, gift sent (and taken back), received,
   "Thank you, Santa!". The QR code of an invitation opens the bot.
7. The owner reveals the Santas (the name is under a spoiler), then "Play again".
8. The administrator: /stats, /status, /broadcast to the players, /admin (in webhook mode).
9. A donation (/donate) and its refund by the administrator (/refund): in Telegram's test environment
   Stars cost nothing, with real accounts choose 50 and refund it.
