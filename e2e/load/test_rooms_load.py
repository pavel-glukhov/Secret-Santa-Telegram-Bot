"""
Many rooms at once: several rooms of 3 to 10 players draw at different times
of the day, each draw run by the scheduler of the running bot when its time
comes (not started by the test). Then every pair talks anonymously and the
administrator sends a broadcast to everybody.

    python scripts/e2e.py load                       (a clean stack, then this scenario)

Settings (environment variables):

    E2E_LOAD_ROOMS        number of rooms, 5 by default
    E2E_LOAD_FIRST_MIN    minutes from the scheduling to the first draw, 3
    E2E_LOAD_SPREAD_MIN   the draws are spread over this many minutes, 12;
                          720 spreads them over 12 hours ("during the day")
    E2E_LOAD_SEED         seed of the random sizes and times, 2026

The first two rooms always draw at the same minute: two draws at once.
"""
import json
import os
import random
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from e2e.driver import User, in_bot, last_seq, sql, status

ROOMS = int(os.environ.get("E2E_LOAD_ROOMS", "5"))
FIRST_MIN = int(os.environ.get("E2E_LOAD_FIRST_MIN", "3"))
SPREAD_MIN = int(os.environ.get("E2E_LOAD_SPREAD_MIN", "12"))
SEED = int(os.environ.get("E2E_LOAD_SEED", "2026"))
MIN_SIZE, MAX_SIZE = 3, 10
# a draw must start this soon after its time, and all its results be sent
DRAW_LATENESS = 90
ADMIN_ID = 5000005  # TELEGRAM_CHAT_ID of the e2e stack (e2e/setup.py)
LANGUAGES = ("ENG", "RU", "ENG", "UK", "KAZ")
FIRST_NAMES = ("Olivia", "Liam", "Emma", "Noah", "Amelia", "Oliver", "Sophia", "Elijah", "Mia", "Lucas",
               "Harper", "Mason", "Evelyn", "Logan", "Abigail", "Ethan", "Ella", "Jacob", "Scarlett", "Aiden")

rng = random.Random(SEED)


@dataclass
class Room:
    index: int
    name: str
    owner: User
    players: list[User]
    delivery: str
    number: int = 0
    typed_time: str = ""
    draw_epoch: float = 0.0
    santa_of: dict[int, int] = field(default_factory=dict)

    @property
    def members(self) -> list[User]:
        return [self.owner, *self.players]


state: dict = {"rooms": [], "users": {}, "report": {}}


def wait_for(check, timeout: float, message: str, poll: float = 0.5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if result := check():
            return result
        time.sleep(poll)
    raise AssertionError(f"timed out after {timeout:.0f} s waiting for {message}")


def stored_job(job_id: str) -> str:
    """'<function path> <next run time>' of a job in the scheduler's Redis store, or 'None'."""
    return in_bot("from app.core.scheduler import JOB_STORES\n"
                  f"job = JOB_STORES['default'].lookup_job('{job_id}')\n"
                  "print(job and f'{job.func_ref} {job.next_run_time.isoformat()}')").strip()


def bot_now() -> datetime:
    """Wall time of the bot container: owners without a timezone type their times in it."""
    return datetime.fromisoformat(in_bot("from datetime import datetime; print(datetime.now().isoformat())").strip())


def open_room(user: User, number: int):
    user.send("/start")
    return user.click(data=f"room_menu_{number}")


def sent_to(user: User, since: int = 0) -> list[dict]:
    return [e for e in status(since)["events"] if e["chat_id"] == user.id and e["kind"] == "send"]


def results_of(room: Room) -> list[tuple[int, int]]:
    rows = sql("select g.sender_id, g.recipient_id from game_results g join rooms r on r.id = g.room_id "
               f"where r.number = {room.number}")
    return [(int(s), int(r)) for s, r in rows]


def name_of(user: User) -> str:
    return user.profile["first_name"]


def _new_user(user_id: int, number: int) -> User:
    language = LANGUAGES[number % len(LANGUAGES)]
    user = User(user_id, f"{FIRST_NAMES[number % len(FIRST_NAMES)]}{number:02d}", "Load",
                f"load_user_{number:02d}", "ru" if language == "RU" else "en")
    user.language = language
    return user


def _sizes() -> list[int]:
    """Room sizes from 3 to 10, the smallest and the largest always among them."""
    sizes = [MIN_SIZE, MAX_SIZE][:ROOMS] + [rng.randint(MIN_SIZE, MAX_SIZE) for _ in range(ROOMS - 2)]
    rng.shuffle(sizes)
    return sizes


def test_plan_the_rooms():
    """Owners and players: the last player of a room also plays in the room before it."""
    sizes = _sizes()
    numbers = iter(range(1, 1000))

    def new_user() -> User:
        number = next(numbers)
        return _new_user(6000000 + number, number)

    rooms: list[Room] = []
    for index, size in enumerate(sizes):
        owner = new_user()
        # a player in two rooms: the draw and the chat must keep the rooms apart
        shared = [rooms[-1].players[0]] if rooms and size > MIN_SIZE else []
        players = [new_user() for _ in range(size - 1 - len(shared))] + shared
        delivery = "mail" if index % 2 else "in_person"
        rooms.append(Room(index, f"Load room {index + 1}", owner, players, delivery))
    state["rooms"] = rooms
    state["users"] = {u.id: u for room in rooms for u in room.members}
    state["report"]["sizes"] = sizes
    assert all(MIN_SIZE <= len(r.members) <= MAX_SIZE for r in rooms)
    assert len({u.id for r in rooms for u in r.members}) < sum(sizes), "some players are in two rooms"


def test_every_user_starts_the_bot_and_chooses_a_language():
    admin = User(ADMIN_ID, "Dan", "Admin", "dan_e2e", "en")
    admin.language = "ENG"
    state["admin"] = admin
    for user in [*state["users"].values(), admin]:
        greeting = user.send("/start")[-1]
        assert user.language in greeting.buttons, f"{name_of(user)}: {greeting.buttons}"
        chosen = user.click(user.language)[-1]
        menu = user.click(next(iter(chosen.buttons)))[-1]
        assert "menu_join_room" in menu.buttons.values(), f"{name_of(user)}: {menu.text}"
    assert sql("select count(*) from users") == [[str(len(state["users"]) + 1)]]


def test_owners_create_the_rooms():
    for room in state["rooms"]:
        owner = room.owner
        owner.send("/start")
        owner.click(data="menu_create_new_room")
        owner.send(room.name)
        owner.send(f"{20 + 10 * room.index} USD")
        owner.click(data=f"create_delivery_{room.delivery}")
        created = owner.send(f"Wish of {name_of(owner)}")
        text = "\n".join(m.html for m in created)
        room.number = int(re.search(r"start=room_(\d+)", text).group(1))
    rows = sql("select number, name, delivery_mode from rooms order by id")
    assert rows == [[str(r.number), r.name, r.delivery] for r in state["rooms"]]


def test_players_join_by_the_invitation_link():
    for room in state["rooms"]:
        for player in room.players:
            invitation = player.send(f"/start room_{room.number}")[-1]
            assert f"room_invite_{room.number}" in invitation.buttons.values(), name_of(player)
            player.click(data=f"room_invite_{room.number}")
            joined = player.send(f"Wish of {name_of(player)} in {room.name}")
            assert any(str(room.number) in m.text for m in joined), f"{name_of(player)}: {joined}"
    for room in state["rooms"]:
        rows = sql("select ru.user_id from rooms_users ru join rooms r on r.id = ru.room_id "
                   f"where r.number = {room.number}")
        assert {int(r[0]) for r in rows} == {u.id for u in room.members}, room.name


def _draw_times() -> list[datetime]:
    """Different minutes of the day; the first two rooms at the same minute."""
    # the owners need about 10 s a room to type the times: the first one must still be ahead
    start = bot_now().replace(second=0, microsecond=0) + timedelta(minutes=max(FIRST_MIN, 2))
    offsets = sorted(rng.sample(range(max(SPREAD_MIN, ROOMS) + 1), ROOMS))
    if ROOMS > 1:
        offsets[1] = offsets[0]
    return [start + timedelta(minutes=m) for m in offsets]


def test_owners_schedule_the_draws_at_different_times():
    since = last_seq()
    for room, draw_at in zip(state["rooms"], _draw_times()):
        room.typed_time = draw_at.strftime("%Y-%m-%d %H:%M")
        owner = room.owner
        open_room(owner, room.number)
        owner.click(data=f"room_start-game_{room.number}")
        owner.click(data=f"room_change-game-dt_{room.number}")
        answer = owner.send(room.typed_time)[-1].text
        assert draw_at.strftime("%b-%d-%Y %H:%M") in answer, f"{room.name}: {answer}"
        job = stored_job(str(room.number))
        assert job.startswith("app.bot.communication.result_mailing:send_result_of_game"), job
        run_at = job.split(" ", 1)[1]
        assert run_at.startswith(draw_at.strftime("%Y-%m-%dT%H:%M")), f"{room.name}: {run_at}"
        room.draw_epoch = datetime.fromisoformat(run_at).timestamp()

    for room in state["rooms"]:
        # the members have no timezone: the day is told in the bot's time, as it was typed
        day = datetime.strptime(room.typed_time, "%Y-%m-%d %H:%M").strftime("%d.%m.%Y")
        for player in room.players:
            notices = [e for e in sent_to(player, since) if f"room_menu_{room.number}" in json.dumps(e)]
            assert notices and any(day in e["text"] for e in notices), f"{name_of(player)} in {room.name}"
    state["report"]["draws"] = {r.name: r.typed_time for r in state["rooms"]}


def _check_the_draw(room: Room) -> dict:
    pairs = results_of(room)
    members = {u.id for u in room.members}
    assert {s for s, _ in pairs} == members and {r for _, r in pairs} == members, room.name
    assert all(s != r for s, r in pairs), f"{room.name}: somebody drew themselves"
    room.santa_of = {r: s for s, r in pairs}
    recipient_of = dict(pairs)
    cycle, current = [], room.owner.id
    while current not in cycle:
        cycle.append(current)
        current = recipient_of[current]
    assert len(cycle) == len(members), f"{room.name}: the pairs make more than one circle"

    users = state["users"]
    delays = []
    for santa_id, recipient_id in pairs:
        santa, recipient = users[santa_id], users[recipient_id]
        results = [e for e in sent_to(santa) if "<tg-spoiler>" in e["text"] and room.name in e["text"]]
        assert len(results) == 1, f"{name_of(santa)} got {len(results)} results of {room.name}"
        result = results[0]
        wish = f"Wish of {name_of(recipient)}" + ("" if recipient is room.owner else f" in {room.name}")
        assert name_of(recipient) in result["text"], f"{name_of(santa)} in {room.name}: {result['text']}"
        assert wish in result["text"], f"{name_of(santa)} in {room.name}: the wish of this room is not shown"
        delays.append(result["time"] - room.draw_epoch)
    assert min(delays) >= -1, f"{room.name}: results {-min(delays):.0f} s before the draw time"
    assert max(delays) <= DRAW_LATENESS, f"{room.name}: results {max(delays):.0f} s after the draw time"
    assert stored_job(str(room.number)) == "None", f"{room.name}: the draw job is still stored"
    return {"players": len(pairs), "first_result_after_s": round(min(delays), 1),
            "last_result_after_s": round(max(delays), 1)}


def _relay(sender: User, addressee: User, room: Room, start: str, text: str, hidden: str) -> None:
    """sender writes in the anonymous chat; addressee gets the text, without `hidden`."""
    since = last_seq()
    if start == "room_closed-con-san":
        open_room(sender, room.number)
    sender.click(data=f"{start}_{room.number}")
    sender.send(text)
    # the result of another room drawing meanwhile names other players: it is not part of the chat
    got = "\n".join(e["text"] for e in sent_to(addressee, since) if "<tg-spoiler>" not in e["text"])
    assert text in got, f"{room.name}: {name_of(addressee)} did not get {text!r}"
    assert str(room.number) in got, f"{room.name}: the relayed message does not name the room"
    assert hidden not in got, f"{room.name}: {hidden} is shown to {name_of(addressee)}: {got}"


def _anonymous_chat(room: Room) -> int:
    """Every recipient writes to the Santa and the Santa answers (the Reply button)."""
    users = state["users"]
    for recipient_id, santa_id in room.santa_of.items():
        recipient, santa = users[recipient_id], users[santa_id]
        _relay(recipient, santa, room, "room_closed-con-san",
               f"Hi Santa of {room.number}-{recipient_id}!", name_of(recipient))
        _relay(santa, recipient, room, "room_closed-con-rec",
               f"Ho-ho-ho, {room.number}-{recipient_id}!", name_of(santa))
    return 2 * len(room.santa_of)


def test_each_draw_runs_on_time_and_its_players_chat_anonymously():
    """
    The bot's own scheduler runs the draws. The rooms whose time has not come
    have no results yet; after a draw its players talk while the others wait.
    """
    report = state["report"].setdefault("rooms", {})
    relayed = 0
    for room in sorted(state["rooms"], key=lambda r: r.draw_epoch):
        # hours to the draw (E2E_LOAD_SPREAD_MIN=720): no need to ask the database all that time
        time.sleep(max(0.0, room.draw_epoch - time.time() - 10))
        wait = room.draw_epoch - time.time() + DRAW_LATENESS
        wait_for(lambda room=room: len(results_of(room)) == len(room.members), max(wait, 30),
                 f"the draw of {room.name} at {room.typed_time}", poll=2)
        for later in state["rooms"]:
            if later.draw_epoch > time.time() + 5:
                assert not results_of(later), f"{later.name} drew before its time"
        report[room.name] = _check_the_draw(room)
        relayed += _anonymous_chat(room)
        report[room.name]["delivery"] = room.delivery
    assert sql("select count(*) from users_messages") == [[str(relayed)]]
    state["report"]["anonymous_messages"] = relayed


def test_the_admin_broadcast_reaches_every_user():
    admin = state["admin"]
    everyone = [*state["users"].values(), admin]
    text = "Merry Christmas to every room!"
    admin.send("/broadcast")
    confirm = admin.send(text)[-1].text
    assert str(len(everyone)) in confirm, confirm
    since = last_seq()
    admin.click(data="admin_broadcast_send")
    report = wait_for(lambda: "Broadcast finished" in admin.last().text and admin.last().text,
                      120, "the broadcast report")
    assert f"Delivered: {len(everyone)}" in report and "Blocked the bot: 0" in report, report

    sent = [e for e in status(since)["events"] if e["kind"] == "send" and text in e["text"]]
    got = sorted(e["chat_id"] for e in sent)
    assert got == sorted(u.id for u in everyone), "each user gets the broadcast exactly once"
    times = sorted(e["time"] for e in sent)
    busiest = max(sum(1 for t in times if start <= t < start + 1) for start in times)
    assert busiest < 30, f"{busiest} messages in one second"
    state["report"]["broadcast"] = {"delivered": len(sent), "busiest_second": busiest,
                                    "took_s": round(times[-1] - times[0], 1)}


def test_no_unexpected_telegram_errors():
    current = status()
    assert not current["errors"], current["errors"]
    assert not current["violations"], current["violations"]
    assert not current["throttled"], current["throttled"]
    unanswered = [c for c in current["callbacks"].values() if not c["answered"]]
    assert not unanswered, unanswered
    state["report"]["calls"] = current["calls"]
    (Path(__file__).parents[1] / "load_last_run.json").write_text(
        json.dumps(state["report"], indent=2, ensure_ascii=False), encoding="utf-8")
