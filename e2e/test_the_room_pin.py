"""A room with a PIN and the limit of guesses, on the real Redis. Runs after test_scenario, with a room of its own."""
import re

from e2e.driver import User, sql, status

ROOM = 987656


def test_a_room_with_a_pin():
    olga, pavel, quentin = User(930001, "Olga"), User(930002, "Pavel"), User(930003, "Quentin")
    for user in (olga, pavel, quentin):
        user.send("/start")
    sql("insert into settings (key, value) values ('pin_enabled', '1') on conflict (key) do update set value = '1'")
    sql("insert into rooms (name, number, budget, owner_id, is_closed) "
        f"values ('Secret room', {ROOM}, '10', {olga.id}, false)")
    sql(f"insert into rooms_users select id, {olga.id} from rooms where number = {ROOM}")

    olga.send("/start")
    for button in ("menu", "config", "pin"):
        olga.click(data=f"room_{button}_{ROOM}")
    olga.send("4815")
    link = re.search(rf"start=(room_{ROOM}_[0-9a-f]{{16}})", olga.last().text).group(1)

    pavel.send(f"/start {link}")
    assert "Secret room" in pavel.last().text
    pavel.click(data=next(data for data in pavel.last().buttons.values() if data.startswith("room_invite_")))
    pavel.send("A mug")
    players = sql(f"select count(*) from rooms_users ru join rooms r on r.id = ru.room_id where r.number = {ROOM}")
    assert players == [["2"]]

    quentin.send(f"/start room_{ROOM}")
    assert "Secret room" not in quentin.last().text
    quentin.click(data=f"room_invite_{ROOM}")
    for _ in range(5):
        quentin.send("0000")
    assert "60" in quentin.last().text
    quentin.send(f"/start room_{ROOM}")
    assert "60" in quentin.last().text
    assert not status()["violations"]
