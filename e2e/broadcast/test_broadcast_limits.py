"""
A broadcast of the administrator to 150 users: the limits of sending.

    python scripts/e2e.py broadcast       (a clean stack, then this scenario)

The bot sends on its own through one limiter (app/bot/communication/
telegram_messaging.py): at most 20 messages a second, so that the answers to
the users' own actions still fit under Telegram's 30 a second. A broadcast
sends one message at a time. Checked here:

- every active user gets the message exactly once, the report counts them right;
- never 30 messages in a second (Telegram's limit), the k-th message is sent
  at least k intervals of the limiter after the first (20 a second);
- "Too Many Requests: retry after 3" stops the sending for 3 seconds and the
  message is then delivered; a 502 is retried after a pause and delivered;
- the users who blocked the bot are counted and marked inactive, a "chat not
  found" is counted as not delivered and the user stays active;
- a user who presses /start during the broadcast is answered at once, not
  after it;
- the emulator never had to answer 429 for its own limits;
- a broadcast interrupted by a restart of the bot goes on after it: everyone
  gets the message, at most one user twice (the one sent to at the moment of
  the restart), the report counts every user once.

Settings: E2E_BROADCAST_USERS (150).
"""
import json
import os
import time
from pathlib import Path

from e2e.driver import User, compose, emulator, fail_next, last_seq, sql, status

USERS = int(os.environ.get("E2E_BROADCAST_USERS", "150"))
ADMIN_ID = 5000005  # TELEGRAM_CHAT_ID of the e2e stack (e2e/setup.py)
FIRST_ID = 7000000
TEXT = "Happy New Year from the e2e broadcast!"
AFTER_RESTART_TEXT = "The second broadcast goes on after a restart"
# the restart comes when this many users got the second broadcast
RESTART_AFTER = 40
# app/bot/communication/telegram_messaging.py: limiter = RateLimiter(interval=0.05)
INTERVAL = 0.05
# a send is stamped when the emulator gets it: the network may bring two closer
JITTER = 0.1
TELEGRAM_PER_SECOND = 30
FLOOD_RETRY_AFTER = 3
# send_message sleeps 2 ** attempt seconds after a 5xx: 1 s after the first one
SERVER_ERROR_PAUSE = 1
# a user's own action is answered within this, even while the broadcast goes on
ANSWER_WITHIN = 3

state: dict = {"report": {}, "troubled": set()}


def wait_for(check, timeout: float, message: str, poll: float = 0.2):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if result := check():
            return result
        time.sleep(poll)
    raise AssertionError(f"timed out after {timeout:.0f} s waiting for {message}")


def is_active(user_id: int) -> bool:
    return sql(f"select is_active from users where user_id = {user_id}") != [["f"]]


def broadcast_sends(since: int) -> list[dict]:
    return sorted((e for e in status(since)["events"] if e["kind"] == "send" and TEXT in e["text"]),
                  key=lambda e: e["time"])


def test_the_users_start_the_bot():
    admin = User(ADMIN_ID, "Dan", "Admin", "dan_e2e", "en")
    greeting = admin.send("/start")[-1]
    assert "ENG" in greeting.buttons, greeting.buttons
    chosen = admin.click("ENG")[-1]
    admin.click(next(iter(chosen.buttons)))
    guests = [User(FIRST_ID + i, f"Guest{i:03d}") for i in range(USERS)]
    for guest in guests:
        guest.send("/start")
    state.update(admin=admin, guests=guests)
    assert sql("select count(*) from users where is_active is not false") == [[str(USERS + 1)]]


def test_some_users_cannot_be_reached_and_telegram_has_troubles():
    guests = state["guests"]
    blocked = guests[:3]
    for guest in blocked:
        guest.block()
    chat_not_found, server_error, flood = guests[3], guests[4], guests[USERS // 2]
    fail_next("sendMessage", 400, "Bad Request: chat not found", chat_id=chat_not_found.id)
    fail_next("sendMessage", 502, "Bad Gateway", chat_id=server_error.id)
    fail_next("sendMessage", 429, f"Too Many Requests: retry after {FLOOD_RETRY_AFTER}",
              chat_id=flood.id, retry_after=FLOOD_RETRY_AFTER)
    state.update(blocked=blocked, chat_not_found=chat_not_found, server_error=server_error, flood=flood)
    state["troubled"] = {u.id for u in [*blocked, chat_not_found, server_error, flood]}


def test_the_admin_sends_the_broadcast():
    admin, guests = state["admin"], state["guests"]
    admin.send("/broadcast")
    confirm = admin.send(TEXT)[-1].text
    assert f"({USERS + 1})" in confirm, confirm

    since = last_seq()
    # pressed through the emulator: the driver would wait for the bot to fall silent, i.e. the whole broadcast
    pressed = emulator("click", {"user_id": admin.id, "data": "admin_broadcast_send"})
    started = time.time()

    # a user presses /start while the broadcast goes on
    wait_for(lambda: len(broadcast_sends(since)) >= 40, 30, "the broadcast to get going")
    asking = guests[-1]
    asked_since, asked_at = last_seq(), time.time()
    emulator("send", {"user_id": asking.id, "text": "/start"})
    answer = wait_for(lambda: [e for e in status(asked_since)["events"]
                               if e["chat_id"] == asking.id and e["kind"] in ("send", "edit")
                               and TEXT not in e.get("text", "")],
                      30, "the answer to /start during the broadcast")[0]
    sent_meanwhile = len(broadcast_sends(since))

    report = wait_for(lambda: "Broadcast finished" in admin.last().text and admin.last().text,
                      120, "the broadcast report")
    finished = time.time()
    assert status()["callbacks"][pressed["callback_id"]]["answered"], "the button was not answered"
    state.update(since=since, started=started, finished=finished, report_text=report,
                 answer_after=answer["time"] - asked_at, sent_meanwhile=sent_meanwhile)


def test_the_report_counts_every_user():
    expected_delivered = USERS + 1 - len(state["blocked"]) - 1
    report = state["report_text"]
    assert f"Delivered: {expected_delivered}" in report, report
    assert f"Blocked the bot: {len(state['blocked'])}" in report, report
    assert "Not delivered for other reasons: 1" in report, report


def test_every_reachable_user_gets_it_exactly_once():
    sends = broadcast_sends(state["since"])
    unreachable = {u.id for u in state["blocked"]} | {state["chat_not_found"].id}
    expected = sorted({ADMIN_ID, *(g.id for g in state["guests"])} - unreachable)
    assert sorted(e["chat_id"] for e in sends) == expected
    state["sends"] = sends


def test_never_30_messages_a_second():
    times = [e["time"] for e in state["sends"]]
    busiest = max(sum(1 for t in times if start <= t < start + 1) for start in times)
    assert busiest < TELEGRAM_PER_SECOND, f"{busiest} messages in one second"
    state["report"]["busiest_second"] = busiest


def test_the_bot_keeps_its_own_pace_of_20_a_second():
    """The k-th message at least k intervals after the first: the pauses only add to that."""
    times = [e["time"] for e in state["sends"]]
    early = [(k, round(times[k] - times[0], 3)) for k in range(1, len(times))
             if times[k] - times[0] < k * INTERVAL - JITTER]
    assert not early, f"sent before their slot (k, seconds after the first): {early[:10]}"
    gaps = [b - a for a, b in zip(times, times[1:])]
    steady = [g for g in gaps if g < 0.5]
    state["report"]["steady_rate_per_s"] = round(len(steady) / sum(steady), 1)
    state["report"]["took_s"] = round(times[-1] - times[0], 1)


def _gap_before(user: User) -> float:
    sends = state["sends"]
    index = next(i for i, e in enumerate(sends) if e["chat_id"] == user.id)
    assert index > 0, "the first message of the broadcast: no gap to measure"
    return sends[index]["time"] - sends[index - 1]["time"]


def test_too_many_requests_stops_the_sending_for_retry_after():
    """Nobody is sent anything until retry_after has passed, then the message is delivered."""
    gap = _gap_before(state["flood"])
    assert gap >= FLOOD_RETRY_AFTER - JITTER, f"sent again {gap:.2f} s after 429 retry_after={FLOOD_RETRY_AFTER}"
    assert gap < FLOOD_RETRY_AFTER + 2, f"{gap:.2f} s pause after retry_after={FLOOD_RETRY_AFTER}"
    longest = max(b["time"] - a["time"] for a, b in zip(state["sends"], state["sends"][1:]))
    assert longest == gap, "the longest pause of the broadcast is the flood limit"
    state["report"]["pause_after_429_s"] = round(gap, 2)


def test_a_server_error_is_retried_after_a_pause():
    gap = _gap_before(state["server_error"])
    assert gap >= SERVER_ERROR_PAUSE - JITTER, f"sent again {gap:.2f} s after 502"
    state["report"]["pause_after_502_s"] = round(gap, 2)


def test_the_unreachable_users():
    for user in state["blocked"]:
        assert not is_active(user.id), f"{user.first_name} blocked the bot and must be marked inactive"
    assert is_active(state["chat_not_found"].id), "one 'chat not found' must not disable the user"


def test_a_user_is_answered_during_the_broadcast():
    assert state["sent_meanwhile"] < USERS, "the broadcast was over before the answer: nothing measured"
    assert state["answer_after"] < ANSWER_WITHIN, f"answered {state['answer_after']:.1f} s after /start"
    state["report"]["answer_during_broadcast_s"] = round(state["answer_after"], 2)


def test_a_broadcast_goes_on_after_a_restart_of_the_bot():
    admin = state["admin"]
    expected = sorted(int(r[0]) for r in sql("select user_id from users where is_active is not false"))
    admin.send("/broadcast")
    admin.send(AFTER_RESTART_TEXT)
    since = last_seq()
    emulator("click", {"user_id": admin.id, "data": "admin_broadcast_send"})

    def received() -> list[int]:
        return [e["chat_id"] for e in status(since)["events"]
                if e["kind"] == "send" and AFTER_RESTART_TEXT in e["text"]]

    wait_for(lambda: len(received()) >= RESTART_AFTER, 60, f"{RESTART_AFTER} messages before the restart")
    compose("restart", "backend")
    before_restart = len(received())
    report = wait_for(lambda: [e["text"] for e in status(since)["events"]
                               if e["chat_id"] == admin.id and "Broadcast finished" in e["text"]],
                      240, "the report of the broadcast after the restart")[0]

    got = received()
    assert sorted(set(got)) == expected, "everyone gets the message after the restart"
    twice = [user_id for user_id in set(got) if got.count(user_id) > 1]
    assert len(twice) <= 1, f"sent twice to {twice}"
    resumed = [e for e in status(since)["events"] if e["chat_id"] == admin.id and "restarted" in e["text"]]
    assert resumed, "the admin is told the broadcast goes on"
    assert f"Delivered: {len(expected)}" in report, report
    state["report"]["restart"] = {"sent_before_restart": before_restart, "recipients": len(expected),
                                  "sent_twice": len(twice), "resumed_notice": resumed[0]["text"]}


def test_telegram_errors_only_for_the_troubled_users():
    current = status()
    troubled = {str(i) for i in state["troubled"]}
    unexpected = [e for e in current["errors"] if e.split(" to ", 1)[1].split(":", 1)[0] not in troubled]
    assert not unexpected, unexpected
    assert not current["throttled"], current["throttled"]
    assert not current["violations"], current["violations"]
    assert not [f for f in current["failures"] if f["times"] > 0], "every planned Telegram error was met"

    state["report"].update({
        "users": USERS + 1,
        "delivered": len(state["sends"]),
        "blocked": [u.first_name for u in state["blocked"]],
        "chat_not_found": state["chat_not_found"].first_name,
        "report_after_s": round(state["finished"] - state["started"], 1),
        "admin_report": state["report_text"],
        "telegram_errors": current["errors"],
    })
    (Path(__file__).parents[1] / "broadcast_last_run.json").write_text(
        json.dumps(state["report"], indent=2, ensure_ascii=False), encoding="utf-8")
