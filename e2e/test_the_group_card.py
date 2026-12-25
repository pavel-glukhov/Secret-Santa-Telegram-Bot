"""An invitation posted in a group. Runs after test_scenario, with a room and users of its own."""
from e2e.driver import User, last_seq, sql, status
from e2e.test_scenario import wait_for

ROOM, GROUP = 987655, -1007777


def _in_group(since: int) -> list[dict]:
    return [e for e in status(since)["events"] if e["chat_id"] == GROUP and e["kind"] in ("send", "edit")]


def test_the_owner_invites_a_group_and_the_card_counts_the_players():
    since = last_seq()
    olaf, petra = User(920001, "Olaf"), User(920002, "Petra")
    for user in (olaf, petra):
        user.send("/start")
    sql("insert into rooms (name, number, budget, owner_id, is_closed) "
        f"values ('Group game', {ROOM}, '10', {olaf.id}, false)")
    sql(f"insert into rooms_users select id, {olaf.id} from rooms where number = {ROOM}")

    petra.send(f"/start group_{ROOM}", expect_reply=False, group_id=GROUP)
    assert _in_group(since) == [], "only the owner may post it"

    olaf.send(f"/start group_{ROOM}", expect_reply=False, group_id=GROUP)
    [card] = wait_for(lambda: _in_group(since), message="the card")
    assert "Group game" in card["text"] and "<b>1</b>" in card["text"] and "Olaf" not in card["text"]
    [[button]] = card["reply_markup"]["inline_keyboard"]
    assert button["url"].endswith(f"?start=room_{ROOM}")

    petra.send(f"/start room_{ROOM}")
    petra.click(data=f"room_invite_{ROOM}")
    petra.send("A warm scarf")
    wait_for(lambda: "<b>2</b>" in _in_group(since)[-1]["text"], message="the second player on the card")

    # a change nobody told the card about: the job of the scheduler finds it
    sql(f"update rooms set budget = '25' where number = {ROOM}")
    wait_for(lambda: "25" in _in_group(since)[-1]["text"], 90, "the new budget on the card")
    assert {e["message_id"] for e in _in_group(since)} == {card["message_id"]}
    assert not status()["violations"]
