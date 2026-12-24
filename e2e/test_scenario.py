"""
One game from the first /start to "Play again", run against the bot in its
container with real PostgreSQL and Redis; Telegram is the emulator. The tests
run in order and share the state of the stack, as real users would.
"""
import json
import re
import time
from datetime import date, timedelta
from pathlib import Path

import pytest

from e2e.driver import compose, fail_next, in_bot, redis, run_job, sql, status

ADDRESS = "Abay avenue 10, Almaty"
PHONE = "+77001112233"
game: dict = {}


def wait_for(check, timeout: float = 15, message: str = "condition"):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if result := check():
            return result
        time.sleep(0.2)
    raise AssertionError(f"timed out waiting for {message}")


def wait_healthy(timeout: float = 150) -> None:
    wait_for(lambda: "(healthy)" in compose("ps", "backend", "--format", "{{.Status}}"),
             timeout, "the bot to be healthy")


def stored_job(job_id: str) -> str:
    """'<function path> <next run time>' of a job in the scheduler's Redis store, or 'None'."""
    return in_bot("from app.core.scheduler import JOB_STORES\n"
                  f"job = JOB_STORES['default'].lookup_job('{job_id}')\n"
                  "print(job and f'{job.func_ref} {job.next_run_time.isoformat()}')").strip()


def migration_head() -> str:
    """The revision no other migration of migration/versions comes after."""
    revisions, parents = set(), set()
    for path in (Path(__file__).parents[1] / "migration" / "versions").glob("*.py"):
        text = path.read_text(encoding="utf-8")
        revisions.add(re.search(r"^revision\b.*?['\"](\w+)['\"]", text, re.M).group(1))
        down = re.search(r"^down_revision\b.*?=(.*)$", text, re.M).group(1)
        parents.update(re.findall(r"['\"](\w+)['\"]", down))
    (head,) = revisions - parents
    return head


def open_room(user, number: int):
    user.send("/start")
    return user.click(data=f"room_menu_{number}")


def test_the_bot_starts_with_its_services():
    assert "(healthy)" in compose("ps", "backend", "--format", "{{.Status}}")
    assert sql("select version_num from alembic_version") == [[migration_head()]]
    assert redis("get", "santa:instance"), "the instance lock is held"
    calls = status()["calls"]
    assert calls.get("getMe") and calls.get("deleteWebhook") and calls.get("getUpdates")


def test_new_users_choose_the_language(users):
    for name, user in users.items():
        greeting = user.send("/start")[-1]
        assert set(greeting.buttons) == {"ENG", "KAZ", "RU", "UK"}, name
        chosen = user.click("RU" if name == "alice" else "ENG")[-1]
        menu = user.click(next(iter(chosen.buttons)))[-1]
        expected = "Главное меню" if name == "alice" else "Main menu"
        assert expected in menu.text, f"{name}: {menu.text}"
    assert sql("select user_id, language from users order by user_id") == [
        [str(u.id), "ru" if n == "alice" else "eng"] for n, u in users.items()]


def _fill_profile(user):
    user.send("/start")
    user.click(data="menu_user_profile")
    user.click(data="profile_edit")
    user.click(data="profile_edit_address")
    user.send(ADDRESS)
    user.click(data="profile_edit")
    user.click(data="profile_edit_number")
    return user.send(PHONE)


def test_address_and_phone_are_stored_encrypted(users):
    for name in ("olga", "alice", "boris"):
        _fill_profile(users[name])
    rows = sql("select encode(encrypted_address, 'escape'), encode(encrypted_number, 'escape') "
               f"from users where user_id = {users['olga'].id}")
    assert rows and rows[0][0] and ADDRESS not in rows[0][0] and PHONE not in rows[0][1]
    profile = users["olga"].click(data="menu_user_profile")[-1].text
    assert ADDRESS in profile and PHONE in profile


def test_owner_creates_a_room(users):
    olga = users["olga"]
    olga.send("/start")
    olga.click("🎁 Create a room")
    olga.send("Family")
    olga.send("50 USD")
    olga.click("📦 Send gifts by post")
    olga.click("🎁 Yes, I play")
    created = olga.send("A good book")
    text = "\n".join(m.text for m in created)
    game["room"] = int(re.search(r"Room number: (\d+)", text).group(1))
    assert f"https://t.me/santa_e2e_bot?start=room_{game['room']}" in text
    assert sql(f"select name, budget, delivery_mode from rooms where number = {game['room']}") == [
        ["Family", "50 USD", "mail"]]


def test_owner_gets_the_qr_code_of_the_invitation(users):
    olga, room = users["olga"], game["room"]
    open_room(olga, room)
    olga.click(data=f"room_qr_{room}")
    (photo,) = [e for e in status()["events"] if e["kind"] == "photo"]
    assert photo["chat_id"] == olga.id and photo["size"] > 100
    assert f"https://t.me/santa_e2e_bot?start=room_{room}" in photo["caption"]


def test_the_organizer_is_not_counted_among_the_players(users):
    """Olga only organizes for a while: the list and the notices count the players without her."""
    olga, room = users["olga"], game["room"]
    open_room(olga, room)
    olga.click(data=f"room_config_{room}")
    olga.click(data=f"room_owner-plays_{room}")
    open_room(olga, room)
    alone = olga.click(data=f"room_member-list_{room}")[-1].text
    assert "Nobody yet" in alone and "not in the draw" in alone, alone
    open_room(olga, room)
    olga.click(data=f"room_config_{room}")
    olga.click(data=f"room_owner-plays_{room}")
    open_room(olga, room)
    playing = olga.click(data=f"room_member-list_{room}")[-1].text
    assert "1) " in playing and "not in the draw" not in playing, playing


def test_players_join_by_the_invitation_link(users):
    room = game["room"]
    for count, name in enumerate(("alice", "boris", "chloe", "dan"), start=2):
        user = users[name]
        invitation = user.send(f"/start room_{room}")[-1]
        assert f"room_invite_{room}" in invitation.buttons.values(), name
        user.click(data=f"room_invite_{room}")
        joined = user.send(f"A gift for {name}")[-1]
        assert str(room) in joined.text
        notice = users["olga"].last().text
        assert users[name].first_name in notice and str(count) in notice, notice
    members = sql(f"select count(*) from rooms_users ru join rooms r on r.id = ru.room_id where r.number = {room}")
    assert members == [["5"]]


def test_a_name_with_html_characters_is_shown_as_is(users):
    """Chloe's name is "Chloe <3 & Co": HTML parse mode must not break on it."""
    open_room(users["olga"], game["room"])
    members = users["olga"].click(data=f"room_member-list_{game['room']}")[-1]
    assert "Chloe <3 & Co" in members.text and "&lt;" in members.html
    assert not [e for e in status()["errors"] if "parse entities" in e]


def test_owner_reminds_the_players_who_are_not_ready(users):
    """Chloe and Dan have no address yet (the room sends gifts by post)."""
    room = game["room"]
    olga = users["olga"]
    open_room(olga, room)
    olga.click(data=f"room_member-list_{room}")
    report = olga.click(data=f"room_nudge_{room}")[-1].text
    assert "Chloe <3 & Co" in report and "Dan" in report and "Alice" not in report
    for name in ("chloe", "dan"):
        reminder = users[name].last().text
        assert "A reminder from the owner of room Family" in reminder and "delivery address" in reminder
    olga.click(data=f"room_member-list_{room}")
    again = olga.click(data=f"room_nudge_{room}")[-1].text
    assert "6 h" in again, again


def test_owner_excludes_a_pair(users):
    room, olga = game["room"], users["olga"]
    alice, boris = users["alice"].id, users["boris"].id
    olga.click(data=f"room_member-list_{room}")
    olga.click(data=f"room_exclusions_{room}")
    olga.click(data=f"room_excl-add_{room}")
    olga.click(data=f"room_excl-a-{alice}_{room}")
    shown = olga.click(data=f"room_excl-b-{alice}-{boris}_{room}")[-1].text
    assert "Alice Player ↔ Boris Player" in shown, shown
    assert sql("select first_id, second_id from room_exclusions") == [[str(alice), str(boris)]]


def test_owner_schedules_the_draw(users):
    room, olga = game["room"], users["olga"]
    open_room(olga, room)
    olga.click(data=f"room_start-game_{room}")
    olga.click(data=f"room_change-game-dt_{room}")
    tomorrow = date.today() + timedelta(days=1)
    olga.click(data=f"cal_day_{tomorrow.isoformat()}")
    olga.click(data="cal_time_1800_2100")
    for name in ("alice", "boris", "chloe", "dan"):
        assert tomorrow.strftime("%d.%m") in users[name].last().text, name
    job = stored_job(str(room))
    assert job.startswith("app.bot.communication.result_mailing:send_result_of_game"), job
    assert tomorrow.isoformat() in job


def test_the_nightly_deletion_of_old_contacts_is_scheduled():
    job = stored_job("contacts-cleanup")
    assert job.startswith("app.bot.communication.contacts_cleanup:delete_old_contacts"), job


def test_a_restart_keeps_the_draw_and_the_dialogs(users):
    """A deploy in the middle: the scheduled draw and a dialog in progress survive."""
    olga = users["olga"]
    olga.send("/start")
    olga.click("🎁 Create a room")
    compose("restart", "backend")
    wait_healthy()
    answer = olga.send("Office")[-1].text
    assert "budget" in answer, f"the dialog continues after the restart: {answer}"
    olga.click("Cancel")
    assert stored_job(str(game["room"])) != "None"


def test_the_reminder_a_day_before_the_draw(users):
    run_job("app.bot.communication.draw_reminder.send_draw_reminder", room_number=game["room"])
    assert "Less than a day until the draw" in users["chloe"].last().text
    summary = users["olga"].last().text
    assert "ready" in summary and "Chloe <3 & Co" in summary, summary


def test_the_draw_with_a_blocked_player_and_a_flood_limit(users):
    """Dan blocked the bot before the draw; Boris's result first gets 429 Too Many Requests."""
    users["dan"].block()
    fail_next("sendMessage", 429, "Too Many Requests: retry after 1", chat_id=users["boris"].id, retry_after=1)
    run_job("app.bot.communication.result_mailing.send_result_of_game", room_number=game["room"])

    pairs = sql("select g.sender_id, g.recipient_id from game_results g join rooms r on r.id = g.room_id "
                f"where r.number = {game['room']}")
    players = {users[n].id for n in ("olga", "alice", "boris", "chloe")}
    assert {int(s) for s, _ in pairs} == players and {int(r) for _, r in pairs} == players
    alice, boris = users["alice"].id, users["boris"].id
    assert not {(int(s), int(r)) for s, r in pairs} & {(alice, boris), (boris, alice)}, "the exclusion holds"
    game["santa_of"] = {int(r): int(s) for s, r in pairs}
    with_address = {users[n].id for n in ("olga", "alice", "boris")}
    olga = users["olga"]
    notice = olga.last().text
    assert "took place without: Dan Admin" in notice, notice
    results = {users[n].id: users[n].last().text for n in ("alice", "boris", "chloe")}
    results[olga.id] = olga.messages()[-2].text
    for santa, recipient in ((int(s), int(r)) for s, r in pairs):
        result = results[santa]
        name = _name_of(users, recipient)
        assert ("A good book" if name == "olga" else f"A gift for {name}") in result, result
        assert (ADDRESS in result) == (recipient in with_address), result
    assert any("Too Many Requests" in e and str(boris) in e for e in status()["errors"])
    assert sql(f"select is_active from users where user_id = {users['dan'].id}") == [["f"]]


def _name_of(users, user_id: int) -> str:
    return next(n for n, u in users.items() if u.id == user_id)


def test_anonymous_chat_with_the_santa(users):
    room, alice = game["room"], users["alice"]
    santa = users[_name_of(users, game["santa_of"][alice.id])]
    open_room(alice, room)
    alice.click(data=f"room_closed-con-san_{room}")
    before = len(santa.messages())
    alice.send("Hi Santa, I love warm socks!")
    relayed = "\n".join(m.text for m in santa.messages()[before:])
    assert "Hi Santa, I love warm socks!" in relayed and "Alice" not in relayed, relayed

    before = len(alice.messages())
    santa.click(data=f"room_closed-con-rec_{room}")
    santa.send("Got it, ho-ho-ho!")
    reply = "\n".join(m.text for m in alice.messages()[before:])
    assert "Got it, ho-ho-ho!" in reply and santa.first_name not in reply, reply


def test_gift_sent_received_and_thanks(users):
    """With the marks taken back, a tracking number and the question after the gift day."""
    room, alice = game["room"], users["alice"]

    def marks() -> list[str]:
        """sent, received, the tracking number of the gift for Alice"""
        (row,) = sql("select g.sent_at is not null, g.received_at is not null, coalesce(g.tracking, '') "
                     "from game_results g join rooms r on r.id = g.room_id "
                     f"where r.number = {room} and g.recipient_id = {alice.id}")
        return row

    santa = users[_name_of(users, game["santa_of"][alice.id])]
    open_room(santa, room)
    santa.click(data=f"room_gift-sent_{room}")
    assert "Санта" in alice.last().text

    santa.click(data=f"room_gift-sent-undo_{room}")
    assert "по ошибке" in alice.last().text
    assert marks() == ["f", "f", ""]

    santa.click(data=f"room_track_{room}")
    santa.send("???")
    saved = santa.send("RB 123 456 789 KZ")[-1].text
    assert "Tracking number saved" in saved, saved
    notice = alice.last().text
    tracking = marks()[2]
    assert tracking and tracking in notice and santa.first_name not in notice, notice
    assert marks()[:2] == ["t", "f"], "a tracking number means the gift is sent"

    # the day after the gift day
    sql(f"update rooms set exchange_date = current_date - 1 where number = {room}")
    ((day,),) = sql(f"select exchange_date from rooms where number = {room}")
    run_job("app.bot.communication.exchange_reminder.send_exchange_followup", room_number=room, exchange_date=day)
    assert "Подарок дошёл?" in alice.last().text
    summary = users["olga"].last().text
    assert "Not marked as received yet" in summary and "Alice" in summary, summary

    open_room(alice, room)
    alice.click(data=f"room_gift-received_{room}")
    alice.click(data=f"room_gift-received-undo_{room}")
    assert "by mistake" in santa.last().text and marks()[:2] == ["t", "f"]
    alice.click(data=f"room_gift-received_{room}")
    alice.click(data=f"room_thank-santa_{room}")
    thanks = santa.last().text
    assert "Thank you, Santa!" in thanks and "Alice" in thanks, thanks


def test_owner_reveals_the_santas(users):
    room, olga = game["room"], users["olga"]
    open_room(olga, room)
    olga.click(data=f"room_reveal_{room}")
    olga.click(data=f"room_reveal-yes_{room}")
    for name in ("boris", "chloe"):
        santa = users[_name_of(users, game["santa_of"][users[name].id])]
        notice = users[name].last()
        assert "revealed" in notice.text and santa.first_name in notice.text, name
        assert "<tg-spoiler>" in notice.html


def test_play_again_invites_the_former_players(users):
    room, olga = game["room"], users["olga"]
    open_room(olga, room)
    olga.click(data=f"room_play-again_{room}")
    olga.click(data=f"room_play-again-yes_{room}")
    rooms = sql("select number from rooms where name = 'Family' order by id")
    assert len(rooms) == 2
    game["second_room"] = int(rooms[1][0])
    for name in ("boris", "chloe"):
        assert f"room_invite_{game['second_room']}" in users[name].last().buttons.values(), name
    assert not any(f"room_invite_{game['second_room']}" in m.buttons.values() for m in users["dan"].messages())


def test_admin_statistics(users):
    dan = users["dan"]
    dan.block(False)
    dan.send("/start")
    stats = dan.send("/stats")[-1].text
    assert "Statistics" in stats and "Users: 5" in stats, stats
    answer = users["boris"].send("/stats", expect_reply=False)
    assert not any("Statistics" in m.text for m in answer), "/stats is for the administrators only"
    game["stats_for_others"] = [m.text for m in answer]


def test_admin_status(users):
    text = users["dan"].send("/status")[-1].text
    assert "PostgreSQL ✅ · Redis ✅" in text, text
    assert f"Instance: ✅ {redis('get', 'santa:instance')}" in text, text
    assert "Broadcast: —" in text and "waiting for their result: 0" in text, text
    panel = users["dan"].send("/admin")[-1].text
    assert "webhook mode only" in panel, "polling mode has no web server for the admin panel"


def test_a_donation_in_stars_and_its_refund(users):
    boris, dan = users["boris"], users["dan"]
    boris.send("/donate")
    boris.click(data="donate_100")
    (invoice,) = [e for e in status()["events"] if e["kind"] == "invoice" and e["chat_id"] == boris.id]
    assert (invoice["currency"], invoice["amount"], invoice["payload"]) == ("XTR", 100, "donate:100")

    boris.pay()
    thanks = wait_for(lambda: "Thank you!" in boris.last().text and boris.last().text, 15, "the thanks")
    assert "100" in thanks
    (checkout,) = [e for e in status()["events"] if e["kind"] == "checkout"]
    assert checkout["ok"] is True
    (charge,) = sql("select telegram_charge_id from donations where amount = 100 "
                    f"and user_id = {boris.id} and refunded_at is null")[0]
    notice = wait_for(lambda: "Donation" in dan.last().text and dan.last().text, 15, "the admin notice")
    assert f"/refund {charge}" in notice, notice
    assert "Donations: 100 Stars · payments 1" in dan.send("/stats")[-1].text

    dan.send(f"/refund {charge}")
    assert "Refunded: 100 Stars" in dan.last().text, dan.last().text
    assert [e["charge"] for e in status()["events"] if e["kind"] == "refund"] == [charge]
    wait_for(lambda: "has been refunded" in boris.last().text, 15, "the refund notice")
    assert "Donations: 0 Stars · payments 0" in dan.send("/stats")[-1].text
    assert "@santa_e2e_support" in boris.send("/paysupport")[-1].text


def test_broadcast_to_many_users_stays_within_the_flood_limit(users):
    from e2e.driver import User
    crowd = [User(5100000 + i, f"Guest{i}") for i in range(40)]
    for guest in crowd:
        guest.send("/start")
    crowd[0].block()
    dan = users["dan"]
    dan.send("/broadcast")
    dan.send("Merry Christmas from the e2e test!")
    since = max(e["seq"] for e in status()["events"])
    dan.click(data="admin_broadcast_send")
    report = wait_for(lambda: "Broadcast finished" in dan.last().text and dan.last().text, 60, "the report")
    assert "Delivered: 44" in report and "Blocked the bot: 1" in report, report

    sent = sorted(e["time"] for e in status(since)["events"]
                  if e["kind"] == "send" and "Merry Christmas" in e.get("text", ""))
    busiest = max(sum(1 for t in sent if start <= t < start + 1) for start in sent)
    game["broadcast_rate"] = busiest
    assert busiest < 30, f"{busiest} messages in one second"
    assert not status()["throttled"]
    assert sql(f"select is_active from users where user_id = {crowd[0].id}") == [["f"]]


def test_the_bot_is_silent_in_a_group_chat(users):
    """In a group its menu would show the member's rooms to everybody."""
    events_before = max(e["seq"] for e in status()["events"])
    users["boris"].send("/start", expect_reply=False, group_id=-1001234)
    users["boris"].send(f"/start room_{game['room']}", expect_reply=False, group_id=-1001234)
    assert [e for e in status(events_before)["events"] if e["chat_id"] == -1001234 and e["kind"] != "user_message"] == []
    assert not [e for e in status()["errors"] if "-1001234" in e]


def test_a_stale_button_of_a_finished_room(users):
    """The exclusions screen of the room before the draw is still in the chat."""
    olga, room = users["olga"], game["room"]
    answer = olga.click(data=f"room_excl-add_{room}")
    assert not any("New exclusion" in m.text for m in answer)


def test_a_graceful_stop_frees_the_instance_lock():
    compose("stop", "backend")
    assert redis("exists", "santa:instance") == "0"
    compose("start", "backend")
    wait_healthy()
    assert redis("exists", "santa:instance") == "1"


@pytest.mark.slow
def test_redis_outage_shows_as_unhealthy_and_recovers(users):
    compose("stop", "redis")
    started = time.monotonic()
    wait_for(lambda: "unhealthy" in compose("ps", "backend", "--format", "{{.Status}}"), 180, "unhealthy")
    game["unhealthy_after"] = round(time.monotonic() - started)
    compose("start", "redis")
    started = time.monotonic()
    wait_healthy(180)
    game["healthy_after"] = round(time.monotonic() - started)
    assert "Main menu" in users["olga"].send("/start")[-1].text


def test_no_unexpected_telegram_errors():
    state = status()
    expected = ("bot was blocked by the user", "Too Many Requests")
    unexpected = [e for e in state["errors"] if not any(x in e for x in expected)]
    assert not unexpected, unexpected
    assert not state["violations"]
    unanswered = [c for c in state["callbacks"].values() if not c["answered"]]
    assert not unanswered, unanswered
    game["errors"] = state["errors"]
    game["calls"] = state["calls"]
    game["callbacks"] = len(state["callbacks"])
    game["slowest_callback_answer"] = round(max(c["answered_after"] for c in state["callbacks"].values()), 2)
    # read by the report of the run
    (Path(__file__).parent / "last_run.json").write_text(json.dumps(game, indent=2, default=str), encoding="utf-8")
