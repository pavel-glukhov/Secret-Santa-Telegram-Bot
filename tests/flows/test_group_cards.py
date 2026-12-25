"""
The invitation to a room in a group: posted by the owner only, kept up to
date, and nothing private in it.
"""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.bot.communication import group_cards
from app.bot.communication.group_cards import refresh_cards
from app.bot.communication.result_mailing import send_result_of_game
from app.core.database.models import GroupCard, User
from app.core.database.repo.rooms import RoomRepo
from tests.factories import make_room, make_user

OWNER, B, C, NEW = 1001, 2002, 3003, 4004
GROUP, OTHER = -1001234, -1005678
ROOM = 791556


@pytest.fixture
async def room(session):
    await make_user(session, OWNER, language="eng", first_name="Olga", timezone="Asia/Almaty")
    for uid, name in ((B, "Boris"), (C, "Chloe"), (NEW, "Nick")):
        await make_user(session, uid, language="eng", first_name=name)
    return await make_room(session, owner_id=OWNER, number=ROOM, name="Tom & <Co>", budget="50 USD", members=(B, C),
                           wishes={OWNER: "secret books", B: "secret socks"})


async def _post(tg, user_id=OWNER, group_id=GROUP, text=f"/start@santa_test_bot group_{ROOM}"):
    await tg.send(user_id, text, group_id=group_id)


async def _cards(session) -> int:
    return (await session.execute(select(func.count(GroupCard.id)))).scalar_one()


def _button(message):
    return message.reply_markup.inline_keyboard[0][0] if message.reply_markup else None


async def test_the_owner_opens_the_choice_of_a_group(tg, session, room):
    await tg.click(OWNER, f"room_menu_{ROOM}")
    assert f"room_group_{ROOM}" in tg.callback_data(OWNER)
    await tg.click(OWNER, f"room_group_{ROOM}")
    assert _button(tg.last_message(OWNER)).url == f"https://t.me/santa_test_bot?startgroup=group_{ROOM}"

    await tg.click(B, f"room_menu_{ROOM}")
    assert f"room_group_{ROOM}" not in tg.callback_data(B)


async def test_the_card_invites_and_shows_nothing_private(tg, session, room):
    await _post(tg)

    [card] = tg.messages(GROUP)
    assert "Tom &amp; &lt;Co&gt;" in card.text and "50 USD" in card.text
    assert "Players so far: <b>3</b>" in card.text and "isn't set yet" in card.text
    assert _button(card).url == f"https://t.me/santa_test_bot?start=room_{ROOM}"
    assert not any(private in card.text for private in ("Olga", "Boris", "Chloe", "secret", "user1001"))
    assert tg.messages(OWNER) == []


async def test_an_owner_who_only_organizes_is_not_counted(tg, session, room):
    await RoomRepo(session).update(ROOM, owner_plays=False)
    await _post(tg)
    assert "Players so far: <b>2</b>" in tg.last_text(GROUP)


@pytest.mark.parametrize("user_id, text", [
    (B, f"/start group_{ROOM}"), (9999, f"/start group_{ROOM}"), (OWNER, "/start group_999999"),
    (OWNER, f"/start@another_bot group_{ROOM}"), (OWNER, f"see /start group_{ROOM}"), (OWNER, "/start group_1x"),
])
async def test_nobody_else_gets_an_answer_in_the_group(tg, session, room, user_id, text):
    await _post(tg, user_id=user_id, text=text)
    assert tg.api.requests == []
    assert await session.get(User, 9999) is None


async def test_a_blocked_owner_posts_nothing(tg, session, room):
    owner = await session.get(User, OWNER)
    owner.banned_at = datetime.now(timezone.utc)
    await session.commit()
    await _post(tg)
    assert tg.api.requests == []


async def test_the_number_of_players_follows_those_who_join_and_leave(tg, session, room):
    await _post(tg)
    await tg.click(NEW, f"room_invite_{ROOM}")
    await tg.send(NEW, "Tea")
    assert "Players so far: <b>4</b>" in tg.last_text(GROUP)

    await tg.click(B, f"room_exit_{ROOM}")
    assert "Players so far: <b>3</b>" in tg.last_text(GROUP)
    await tg.click(OWNER, f"room_kick-yes-{C}_{ROOM}")
    assert "Players so far: <b>2</b>" in tg.last_text(GROUP)
    assert len({m.message_id for m in tg.messages(GROUP)}) == 1, "one message, edited"


async def test_the_job_shows_the_other_changes_and_edits_nothing_twice(tg, session, room):
    await _post(tg)
    # 20:00 UTC is already the next day for the owner in Almaty
    draw_at = (datetime.now(timezone.utc) + timedelta(days=3)).replace(hour=20, minute=0, second=0, microsecond=0)
    await RoomRepo(session).update(ROOM, name="Family", draw_at=draw_at)
    await refresh_cards()
    text = tg.last_text(GROUP)
    assert "Family" in text and f"Draw day: {draw_at + timedelta(days=1):%d.%m.%Y}" in text

    requests = len(tg.api.requests)
    await refresh_cards()
    assert len(tg.api.requests) == requests


async def test_after_the_draw_the_card_says_so_and_is_left_alone(tg, session, room):
    await _post(tg)
    await send_result_of_game(room_number=ROOM)
    await refresh_cards()
    card = tg.last_message(GROUP)
    assert "has taken place" in card.text and "Players: 3" in card.text and _button(card) is None
    assert await _cards(session) == 0


async def test_a_closed_room_can_be_opened_again(tg, session, room):
    await _post(tg)
    await RoomRepo(session).update(ROOM, is_closed=True)
    await refresh_cards()
    assert "closed for now" in tg.last_text(GROUP) and _button(tg.last_message(GROUP)) is None
    await RoomRepo(session).update(ROOM, is_closed=False)
    await refresh_cards()
    assert "Players so far" in tg.last_text(GROUP) and _button(tg.last_message(GROUP))


async def test_the_card_of_a_deleted_room(tg, session, room):
    await _post(tg)
    await RoomRepo(session).delete(ROOM)
    await refresh_cards()
    assert "cancelled" in tg.last_text(GROUP) and _button(tg.last_message(GROUP)) is None
    assert await _cards(session) == 0


async def test_a_second_card_in_the_group_replaces_the_first(tg, session, room):
    await _post(tg)
    first = tg.last_message(GROUP).message_id
    await _post(tg)
    await _post(tg, group_id=OTHER)
    assert [m.message_id for m in tg.api.requests if type(m).__name__ == "DeleteMessage"] == [first]
    assert await _cards(session) == 2
    await RoomRepo(session).update(ROOM, budget="70 USD")
    await refresh_cards()
    assert "70 USD" in tg.last_text(GROUP) and "70 USD" in tg.last_text(OTHER)


async def test_a_group_that_does_not_let_the_bot_write(tg, session, room):
    tg.api.blocked.add(GROUP)
    await _post(tg)
    assert "wasn't posted" in tg.last_text(OWNER)
    assert await _cards(session) == 0


async def test_a_closed_room_is_not_announced(tg, session, room):
    await RoomRepo(session).update(ROOM, is_closed=True)
    await _post(tg)
    assert tg.messages(GROUP) == [] and "wasn't posted" in tg.last_text(OWNER)


async def test_a_card_deleted_in_the_group_is_forgotten(tg, session, room):
    await _post(tg)
    tg.api.bot_messages.clear()
    await RoomRepo(session).update(ROOM, budget="70 USD")
    await refresh_cards()
    assert await _cards(session) == 0


async def test_without_a_connection_the_card_is_updated_later(tg, session, room):
    await _post(tg)
    await RoomRepo(session).update(ROOM, budget="70 USD")
    tg.api.down = True
    await refresh_cards()
    tg.api.down = False
    assert "50 USD" in tg.last_text(GROUP) and await _cards(session) == 1
    await refresh_cards()
    assert "70 USD" in tg.last_text(GROUP)


async def test_an_error_is_never_told_to_the_group(tg, session, room, monkeypatch):
    async def breaks(*args):
        raise RuntimeError("boom")

    monkeypatch.setattr(group_cards, "_view", breaks)
    await _post(tg)
    assert tg.api.requests == []
