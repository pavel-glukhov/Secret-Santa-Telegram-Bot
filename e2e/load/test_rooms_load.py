"""
Many rooms at once: several rooms of 3 to 10 players draw at different times
of the day, each draw run by the scheduler of the running bot when its time
comes (not started by the test). Then every pair talks anonymously and the
administrator sends a broadcast to everybody.

Besides the ordinary rooms there are rooms where Telegram does not let every
message through, to see how the bot copes (PROBLEM_ROOMS):

    blocked         two players blocked the bot, one deleted the account: the draw
                    goes on without them, the owner is told who was left out
    too_few         two of four players blocked the bot: fewer than three can be
                    reached, the room is closed and the owner is told
    owner_blocked   the owner blocked the bot: the players draw, nobody is told;
                    after the draw a Santa blocks the bot and the recipient's
                    message to the Santa is reported as not delivered
    send_errors     the results meet 429, 502 twice, 403 and 400: the first two
                    are retried and delivered; the owner is told whose result
                    did not arrive, and it comes as soon as they open the bot
    check_errors    the check before the draw meets 429 and 500: both are
                    retried, both players stay in the draw
    organizer       the owner only organizes the room: the players draw without
                    the owner, who is told the draw took place

    python scripts/e2e.py load                       (a clean stack, then this scenario)

Settings (environment variables):

    E2E_LOAD_ROOMS        number of ordinary rooms, 5 by default
    E2E_LOAD_FIRST_MIN    minutes from the scheduling to the first draw, 4
    E2E_LOAD_SPREAD_MIN   the draws are spread over this many minutes, 15;
                          720 spreads them over 12 hours ("during the day")
    E2E_LOAD_SEED         seed of the random sizes and times, 2026

Two rooms always draw at the same minute: two draws at once.
"""
import json
import os
import random
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from e2e.driver import User, fail_next, in_bot, last_seq, sql, status

ROOMS = int(os.environ.get("E2E_LOAD_ROOMS", "5"))
FIRST_MIN = int(os.environ.get("E2E_LOAD_FIRST_MIN", "4"))
SPREAD_MIN = int(os.environ.get("E2E_LOAD_SPREAD_MIN", "15"))
SEED = int(os.environ.get("E2E_LOAD_SEED", "2026"))
MIN_SIZE, MAX_SIZE = 3, 10
# kind of a problem room: its size
PROBLEM_ROOMS = {"blocked": 6, "too_few": 4, "owner_blocked": 5, "send_errors": 6, "check_errors": 4,
                 "organizer": 4}
# rooms.name holds 16 characters: the bot refuses a longer name
ROOM_NAME_MAX = 16
PROBLEM_NAMES = {"blocked": "Blocked room", "too_few": "Too few room", "owner_blocked": "No owner room",
                 "send_errors": "Send errors room", "check_errors": "Check errors",
                 "organizer": "Organizer room"}
# a draw must start this soon after its time, and all its results be sent
DRAW_LATENESS = 90
ADMIN_ID = 5000005  # TELEGRAM_CHAT_ID of the e2e stack (e2e/setup.py)
LANGUAGES = ("ENG", "RU", "ENG", "UK", "KAZ")
DICTS = Path(__file__).resolve().parents[2] / "app" / "bot" / "languages" / "dicts"
FIRST_NAMES = ("Olivia", "Liam", "Emma", "Noah", "Amelia", "Oliver", "Sophia", "Elijah", "Mia", "Lucas",
               "Harper", "Mason", "Evelyn", "Logan", "Abigail", "Ethan", "Ella", "Jacob", "Scarlett", "Aiden")
# what Telegram answers to the users the test makes unreachable
BLOCKED = (403, "Forbidden: bot was blocked by the user")
DEACTIVATED = (403, "Forbidden: user is deactivated")
CHAT_NOT_FOUND = (400, "Bad Request: chat not found")
BAD_GATEWAY = (502, "Bad Gateway")
SERVER_ERROR = (500, "Internal Server Error")
TOO_MANY = (429, "Too Many Requests: retry after 2")

rng = random.Random(SEED)


@dataclass
class Room:
    index: int
    name: str
    owner: User
    players: list[User]
    delivery: str
    kind: str = "ordinary"
    number: int = 0
    typed_time: str = ""
    draw_epoch: float = 0.0
    santa_of: dict[int, int] = field(default_factory=dict)

    @property
    def members(self) -> list[User]:
        return [self.owner, *self.players]


state: dict = {
    "rooms": [], "users": {}, "report": {},
    # users the test made unreachable: Telegram errors to them are expected
    "troubled": set(),
    # users who have the bot blocked right now
    "blocked_now": set(),
    "relayed": 0,
}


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


def is_active(user: User) -> bool:
    return sql(f"select is_active from users where user_id = {user.id}") != [["f"]]


def name_of(user: User) -> str:
    return user.profile["first_name"]


def phrase(user: User, path: str) -> str:
    """
    The longest fixed part of a text of the bot in the user's language (the
    text between its placeholders), e.g. phrase(user, "result_mailing.left_out").
    """
    code = {"ENG": "eng", "RU": "ru", "UK": "uk", "KAZ": "kaz"}[user.language]
    text = json.loads((DICTS / f"{code}.json").read_text(encoding="utf-8"))[code]
    for key in path.split("."):
        text = text[key]
    part = max(re.split(r"\{[^}]*\}", text), key=len)
    assert len(part) >= 10, f"{path}: too short to look for: {part!r}"
    return part


def block(user: User) -> None:
    user.block()
    state["troubled"].add(user.id)
    state["blocked_now"].add(user.id)


def fail(user: User, method: str, answer: tuple[int, str], times: int = 1) -> None:
    """The next `times` calls of method to the user fail with Telegram's answer."""
    code, description = answer
    fail_next(method, code, description, times=times, chat_id=user.id,
              retry_after=2 if code == 429 else None)
    state["troubled"].add(user.id)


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


def room_of(kind: str) -> Room:
    return next(r for r in state["rooms"] if r.kind == kind)


def test_plan_the_rooms():
    """
    Ordinary rooms: the last player of a room also plays in the room before
    it. Problem rooms: players of their own, so that what breaks there does
    not touch the other rooms.
    """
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
        # two digits: "Load room 1" is not a part of "Load room 10"
        rooms.append(Room(index, f"Load room {index + 1:02d}", owner, players, delivery))
    for kind, size in PROBLEM_ROOMS.items():
        index = len(rooms)
        delivery = "mail" if kind == "send_errors" else "in_person"
        rooms.append(Room(index, PROBLEM_NAMES[kind], new_user(), [new_user() for _ in range(size - 1)],
                          delivery, kind))
    state["rooms"] = rooms
    state["users"] = {u.id: u for room in rooms for u in room.members}
    state["report"]["sizes"] = {r.name: len(r.members) for r in rooms}
    assert all(MIN_SIZE <= len(r.members) <= MAX_SIZE for r in rooms)
    assert all(len(r.name) <= ROOM_NAME_MAX for r in rooms), [r.name for r in rooms]
    assert len({r.name for r in rooms}) == len(rooms)
    assert len({u.id for r in rooms for u in r.members}) < sum(len(r.members) for r in rooms), \
        "some players are in two rooms"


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
        if room.kind == "organizer":
            created = owner.click(data="create_owner_organizes")
        else:
            owner.click(data="create_owner_plays")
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
    """Different minutes of the day; the first two at the same minute."""
    count = len(state["rooms"])
    # the owners need about 10 s a room to type the times: the first one must still be ahead
    start = bot_now().replace(second=0, microsecond=0) + timedelta(minutes=max(FIRST_MIN, 3))
    offsets = sorted(rng.sample(range(max(SPREAD_MIN, count) + 1), count))
    offsets[1] = offsets[0]
    return [start + timedelta(minutes=m) for m in offsets]


def test_owners_schedule_the_draws_at_different_times():
    since = last_seq()
    # the problem rooms draw among the ordinary ones, not all at the end
    order = list(state["rooms"])
    rng.shuffle(order)
    for room, draw_at in zip(order, _draw_times()):
        room.typed_time = draw_at.strftime("%Y-%m-%d %H:%M")
        owner = room.owner
        open_room(owner, room.number)
        owner.click(data=f"room_start-game_{room.number}")
        owner.click(data=f"room_change-game-dt_{room.number}")
        answer = owner.send(room.typed_time)[-1].text
        assert draw_at.strftime("%d.%m.%Y %H:%M") in answer, f"{room.name}: {answer}"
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
    state["report"]["draws"] = {r.name: r.typed_time for r in sorted(state["rooms"], key=lambda r: r.draw_epoch)}


def test_some_players_become_unreachable_before_the_draws():
    """After the draw notices: blocked bots, a deleted account, Telegram errors waiting for the draw."""
    first_draw = min(r.draw_epoch for r in state["rooms"])
    assert time.time() < first_draw - 5, "the draws started before the troubles were set: raise E2E_LOAD_FIRST_MIN"

    room = room_of("blocked")
    block(room.players[0])
    block(room.players[1])
    fail(room.players[2], "sendChatAction", DEACTIVATED)

    room = room_of("too_few")
    block(room.players[0])
    block(room.players[1])

    block(room_of("owner_blocked").owner)

    room = room_of("send_errors")
    fail(room.players[0], "sendMessage", TOO_MANY)
    fail(room.players[1], "sendMessage", BAD_GATEWAY, times=2)
    fail(room.players[2], "sendMessage", BLOCKED)  # blocked between the check and the result
    fail(room.players[3], "sendMessage", CHAT_NOT_FOUND)

    room = room_of("check_errors")
    fail(room.players[0], "sendChatAction", SERVER_ERROR)
    fail(room.players[1], "sendChatAction", TOO_MANY)
    assert len(status()["failures"]) == 7


def _check_the_draw(room: Room, players: list[User], undelivered: tuple[User, ...] = ()) -> dict:
    """
    The pairs make one circle of the players; every Santa but the undelivered
    ones gets exactly one result of the room, with the recipient's name and
    wish, in time.
    """
    pairs = results_of(room)
    ids = {u.id for u in players}
    assert {s for s, _ in pairs} == ids and {r for _, r in pairs} == ids, \
        f"{room.name}: the draw is among {sorted(s for s, _ in pairs)}, expected {sorted(ids)}"
    assert all(s != r for s, r in pairs), f"{room.name}: somebody drew themselves"
    room.santa_of = {r: s for s, r in pairs}
    recipient_of = dict(pairs)
    cycle, current = [], pairs[0][0]
    while current not in cycle:
        cycle.append(current)
        current = recipient_of[current]
    assert len(cycle) == len(ids), f"{room.name}: the pairs make more than one circle"

    users = state["users"]
    missed = {u.id for u in undelivered}

    def results_for(santa: User) -> list[dict]:
        return [e for e in sent_to(santa) if "<tg-spoiler>" in e["text"] and room.name in e["text"]]

    # the pairs are stored first, then sent: wait for the results (retries take seconds)
    wait_for(lambda: all(results_for(users[s]) for s, _ in pairs if s not in missed),
             max(room.draw_epoch + DRAW_LATENESS - time.time(), 10), f"the results of {room.name}", poll=1)
    delays = []
    for santa_id, recipient_id in pairs:
        santa, recipient = users[santa_id], users[recipient_id]
        results = results_for(santa)
        if santa_id in missed:
            assert not results, f"{room.name}: {name_of(santa)} was expected not to get the result"
            continue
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


def _no_result_for(room: Room, users: list[User]) -> None:
    for user in users:
        got = [e for e in sent_to(user) if "<tg-spoiler>" in e["text"] and room.name in e["text"]]
        assert not got, f"{room.name}: {name_of(user)} took no part in the draw but got a result"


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
    state["relayed"] += 1


def _anonymous_chat(room: Room, skip: set[int] = frozenset()) -> None:
    """Every recipient writes to the Santa and the Santa answers (the Reply button)."""
    users = state["users"]
    for recipient_id, santa_id in room.santa_of.items():
        if {recipient_id, santa_id} & skip:
            continue
        recipient, santa = users[recipient_id], users[santa_id]
        _relay(recipient, santa, room, "room_closed-con-san",
               f"Hi Santa of {room.number}-{recipient_id}!", name_of(recipient))
        _relay(santa, recipient, room, "room_closed-con-rec",
               f"Ho-ho-ho, {room.number}-{recipient_id}!", name_of(santa))


def _ordinary(room: Room) -> dict:
    outcome = _check_the_draw(room, room.members)
    _anonymous_chat(room)
    return outcome


def _blocked(room: Room) -> dict:
    """Two players blocked the bot, one deleted the account: the others draw."""
    left_out = room.players[:3]
    outcome = _check_the_draw(room, [room.owner, *room.players[3:]])
    _no_result_for(room, left_out)
    for user in left_out:
        assert not is_active(user), f"{name_of(user)} could not be reached and must be marked inactive"
    owner = room.owner
    notice = wait_for(lambda: [e["text"] for e in sent_to(owner)
                               if phrase(owner, "result_mailing.left_out") in e["text"]],
                      30, f"the owner of {room.name} to learn who was left out")
    for user in left_out:
        assert name_of(user) in notice[0], f"{name_of(user)} is not named to the owner: {notice[0]}"
    _anonymous_chat(room)

    # one of them unblocks the bot later: active again, the room says the draw was without them
    back = room.players[0]
    back.block(False)
    state["blocked_now"].discard(back.id)
    back.send("/start")
    assert is_active(back), f"{name_of(back)} is active again after /start"
    view = open_room(back, room.number)[-1].html
    assert phrase(back, "messages.rooms_menu.main.room_closed_not_participant") in view, view
    return {**outcome, "left_out": [name_of(u) for u in left_out]}


def _too_few(room: Room) -> dict:
    """Two of four blocked the bot: two can be reached, the room is closed without a draw."""
    owner = room.owner
    notice = wait_for(lambda: [e for e in sent_to(owner)
                               if phrase(owner, "result_mailing.message_text") in e["text"]],
                      max(room.draw_epoch + DRAW_LATENESS - time.time(), 10),
                      f"the owner of {room.name} to learn that the draw did not happen", poll=1)
    assert notice[0]["time"] >= room.draw_epoch - 1, "told before the draw time"
    assert not results_of(room), f"{room.name}: a draw with two players"
    assert sql(f"select is_closed from rooms where number = {room.number}") == [["t"]]
    assert stored_job(str(room.number)) == "None"
    _no_result_for(room, room.members)
    view = open_room(owner, room.number)[-1].html
    assert phrase(owner, "messages.rooms_menu.main.room_closed_uns") in view, view
    return {"players": 0, "closed": True}


def _owner_blocked(room: Room) -> dict:
    """
    The owner blocked the bot: the players draw and nobody is told about the
    owner. After the draw a Santa blocks the bot too: the recipient's message
    to the Santa is not delivered, and the recipient is told so.
    """
    owner = room.owner
    outcome = _check_the_draw(room, room.players)
    _no_result_for(room, [owner])
    assert not is_active(owner)

    recipient_id, santa_id = next(iter(room.santa_of.items()))
    users = state["users"]
    recipient, santa = users[recipient_id], users[santa_id]
    block(santa)
    since = last_seq()
    open_room(recipient, room.number)
    recipient.click(data=f"room_closed-con-san_{room.number}")
    recipient.send("Are you there, Santa?")
    assert not sent_to(santa, since), "a blocked Santa cannot get messages"
    told = "\n".join(e["text"] for e in status(since)["events"]
                     if e["chat_id"] == recipient.id and e["kind"] in ("send", "edit"))
    assert phrase(recipient, "messages.communication_menu.message_to_sender.msg_not_delivered") in told, told
    _anonymous_chat(room, skip={santa_id})
    return {**outcome, "santa_blocked_after_the_draw": name_of(santa)}


def _send_errors(room: Room) -> dict:
    """
    The results meet 429 and 502 twice (retried: delivered), 403 and 400
    (given up): the owner is told whose result did not arrive; when those
    two open the bot, the result comes once and the owner learns it.
    """
    owner, missed = room.owner, tuple(room.players[2:4])
    outcome = _check_the_draw(room, room.members, undelivered=missed)
    users = state["users"]
    recipient_of = {s: r for r, s in room.santa_of.items()}
    notice = wait_for(lambda: [e["text"] for e in sent_to(owner)
                               if phrase(owner, "result_mailing.not_delivered") in e["text"]],
                      30, f"the owner of {room.name} to learn whose result did not arrive")
    assert all(name_of(u) in notice[0] for u in missed), notice[0]
    assert sql("select count(*) from game_results g join rooms r on r.id = g.room_id "
               f"where r.number = {room.number} and g.result_delivered_at is null") == [[str(len(missed))]]
    assert phrase(owner, "messages.rooms_menu.gift_status.results_waiting") in open_room(owner, room.number)[-1].html

    def results_for(santa: User) -> list[dict]:
        return [e for e in sent_to(santa) if "<tg-spoiler>" in e["text"] and room.name in e["text"]]

    for santa in missed:
        recipient = users[recipient_of[santa.id]]
        view = open_room(santa, room.number)[-1].html
        assert name_of(recipient) in view, f"{name_of(santa)} does not see the recipient in the room menu: {view}"
        (late,) = wait_for(lambda: results_for(santa), 15, f"the result of {name_of(santa)} to come late")
        assert name_of(recipient) in late["text"], late["text"]
        wait_for(lambda: [e for e in sent_to(owner) if name_of(santa) in e["text"]
                          and phrase(owner, "result_mailing.delivered_late") in e["text"]],
                 15, f"the owner of {room.name} to learn {name_of(santa)} got the result")
        santa.send("/start")
        assert len(results_for(santa)) == 1, f"{name_of(santa)} got the result of {room.name} twice"
    assert sql("select count(*) from game_results g join rooms r on r.id = g.room_id "
               f"where r.number = {room.number} and g.result_delivered_at is null") == [["0"]]
    _anonymous_chat(room)
    return {**outcome, "results_delivered_late": [name_of(u) for u in missed]}


def _check_errors(room: Room) -> dict:
    """The check before the draw meets 429 and 500: both are retried (see the test below)."""
    in_draw = {s for s, _ in results_of(room)}
    unsure = room.players[0]  # 500 on the check
    must = [u for u in room.members if u is not unsure]
    players = must + ([unsure] if unsure.id in in_draw else [])
    outcome = _check_the_draw(room, players)
    state["server_error_dropped"] = unsure.id not in in_draw
    _anonymous_chat(room)
    return {**outcome, "player_with_500_on_the_check_in_the_draw": unsure.id in in_draw}


def _organizer(room: Room) -> dict:
    """The owner only organizes: the players draw, the owner is told and sees the room as its organizer."""
    owner = room.owner
    outcome = _check_the_draw(room, room.players)
    _no_result_for(room, [owner])
    notice = wait_for(lambda: [e["text"] for e in sent_to(owner)
                               if phrase(owner, "result_mailing.organizer_draw_done") in e["text"]],
                      30, f"the organizer of {room.name} to learn the draw took place")
    assert str(len(room.players)) in notice[0], notice[0]
    view = open_room(owner, room.number)[-1].html
    assert phrase(owner, "messages.rooms_menu.main.room_closed_organizer") in view, view
    _anonymous_chat(room)
    return {**outcome, "organizer_told": True}


CHECKS = {"ordinary": _ordinary, "blocked": _blocked, "too_few": _too_few, "owner_blocked": _owner_blocked,
          "send_errors": _send_errors, "check_errors": _check_errors, "organizer": _organizer}


def _draw_done(room: Room) -> bool:
    if room.kind == "too_few":
        return sql(f"select is_closed from rooms where number = {room.number}") == [["t"]]
    return bool(results_of(room))


def test_each_draw_runs_on_time_and_its_players_chat_anonymously():
    """
    The bot's own scheduler runs the draws. The rooms whose time has not come
    have no results yet; after a draw its players talk while the others wait.
    """
    report = state["report"].setdefault("rooms", {})
    for room in sorted(state["rooms"], key=lambda r: r.draw_epoch):
        # hours to the draw (E2E_LOAD_SPREAD_MIN=720): no need to ask the database all that time
        time.sleep(max(0.0, room.draw_epoch - time.time() - 10))
        wait = room.draw_epoch - time.time() + DRAW_LATENESS
        wait_for(lambda room=room: _draw_done(room), max(wait, 30),
                 f"the draw of {room.name} at {room.typed_time}", poll=2)
        for later in state["rooms"]:
            if later.draw_epoch > time.time() + 5:
                assert not results_of(later), f"{later.name} drew before its time"
        report[room.name] = {"kind": room.kind, "delivery": room.delivery, "draw": room.typed_time,
                             **CHECKS[room.kind](room)}
    assert sql("select count(*) from users_messages") == [[str(state["relayed"])]]
    state["report"]["anonymous_messages"] = state["relayed"]


def test_a_telegram_server_error_on_the_check_does_not_leave_a_player_out():
    """checking_user_is_active retries a 5xx answer as it does a flood limit."""
    assert "server_error_dropped" in state, "the room check_errors was not checked"
    assert not state["server_error_dropped"], "a single 500 on the check left the player out of the draw"


def test_the_admin_broadcast_reaches_every_active_user():
    """The users who blocked the bot are counted as such and marked inactive."""
    admin = state["admin"]
    everyone = {u.id: u for u in [*state["users"].values(), admin]}
    active = {int(r[0]) for r in sql("select user_id from users where is_active is not false")}
    blocked = active & state["blocked_now"]
    reachable = active - blocked
    text = "Merry Christmas to every room!"
    admin.send("/broadcast")
    confirm = admin.send(text)[-1].text
    assert str(len(active)) in confirm, confirm
    since = last_seq()
    admin.click(data="admin_broadcast_send")
    report = wait_for(lambda: "Broadcast finished" in admin.last().text and admin.last().text,
                      120, "the broadcast report")
    assert f"Delivered: {len(reachable)}" in report and f"Blocked the bot: {len(blocked)}" in report, report
    assert "Not delivered for other reasons: 0" in report, report

    sent = [e for e in status(since)["events"] if e["kind"] == "send" and text in e["text"]]
    assert sorted(e["chat_id"] for e in sent) == sorted(reachable), "each reachable user gets it exactly once"
    for user_id in blocked:
        assert not is_active(everyone[user_id]), "a user who blocked the bot is marked inactive"
    times = sorted(e["time"] for e in sent)
    busiest = max(sum(1 for t in times if start <= t < start + 1) for start in times)
    assert busiest < 30, f"{busiest} messages in one second"
    state["report"]["broadcast"] = {"active": len(active), "delivered": len(sent), "blocked": len(blocked),
                                    "busiest_second": busiest, "took_s": round(times[-1] - times[0], 1)}


def test_telegram_errors_only_for_the_unreachable_users():
    current = status()
    troubled = {str(user_id) for user_id in state["troubled"]}
    # "<method> to <chat id>: <description>"
    unexpected = [e for e in current["errors"] if e.split(" to ", 1)[1].split(":", 1)[0] not in troubled]
    assert not unexpected, unexpected
    assert not current["violations"], current["violations"]
    assert not current["throttled"], current["throttled"]
    assert not [f for f in current["failures"] if f["times"] > 0], "every planned Telegram error was met"
    unanswered = [c for c in current["callbacks"].values() if not c["answered"]]
    assert not unanswered, unanswered
    state["report"]["telegram_errors"] = current["errors"]
    state["report"]["calls"] = current["calls"]
    (Path(__file__).parents[1] / "load_last_run.json").write_text(
        json.dumps(state["report"], indent=2, ensure_ascii=False), encoding="utf-8")
