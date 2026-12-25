"""
The bot is killed (SIGKILL: no shutdown) while it sends the results of a draw.
Runs after test_scenario on the same stack, with a room and users of its own.
"""
from e2e.driver import User, compose, fail_next, in_bot, sql
from e2e.test_scenario import wait_for, wait_healthy

ROOM, NAME = 987654, "Unfinished"
PLAYERS = {910001: "Una", 910002: "Viktor", 910003: "Wanda", 910004: "Xenia"}
LATE = 910004


def _delivered() -> int:
    return int(sql("select count(g.result_delivered_at) from game_results g join rooms r on r.id = g.room_id "
                   f"where r.number = {ROOM}")[0][0])


def _pairs() -> list[list[str]]:
    return sql("select g.sender_id, g.recipient_id from game_results g join rooms r on r.id = g.room_id "
               f"where r.number = {ROOM} order by g.sender_id")


def test_a_draw_killed_in_the_middle_is_finished_after_the_start():
    users = {user_id: User(user_id, name) for user_id, name in PLAYERS.items()}
    for user in users.values():
        user.send("/start")
    sql(f"insert into rooms (name, number, budget, owner_id, is_closed) values ('{NAME}', {ROOM}, '10', 910001, false)")
    sql(f"insert into rooms_users select r.id, u.user_id from rooms r, users u where r.number = {ROOM} "
        f"and u.user_id in ({', '.join(map(str, PLAYERS))})")
    # Telegram answers 502 to one of them: the bot tries again for 7 seconds, and is killed meanwhile
    fail_next("sendMessage", 502, "Bad Gateway", times=3, chat_id=LATE)

    # the draw is due and has no job, as after a crash or the loss of Redis: it is found within a minute
    sql(f"update rooms set draw_at = now() where number = {ROOM}")
    wait_for(lambda: _delivered() == 3, 90, "three results of four")
    compose("kill", "backend")
    assert _delivered() == 3, "killed too late"
    drawn = _pairs()
    assert len(drawn) == 4

    compose("start", "backend")
    wait_healthy()
    wait_for(lambda: sql(f"select draw_at is null from rooms where number = {ROOM}") == [["t"]], 90, "the end of the draw")

    assert _delivered() == 4
    assert _pairs() == drawn, "the pairs stay the same"
    for user in users.values():
        assert sum(NAME in m.text for m in user.messages()) == 1, f"{user.first_name} got the result once"
    assert in_bot("from app.core.scheduler import JOB_STORES\n"
                  f"print(JOB_STORES['default'].lookup_job('{ROOM}'))").strip() == "None"
