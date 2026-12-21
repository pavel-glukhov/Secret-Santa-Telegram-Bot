"""The bot works only in private chats: in a group it would show a member's rooms to everybody."""
from app.core.database.models import User
from tests.factories import make_room, make_user

OWNER, B = 1001, 2002
GROUP = -1001234
ROOM = 791555


async def test_start_in_a_group_is_ignored(tg, session):
    await make_user(session, OWNER, language="eng", first_name="Olga")
    await make_room(session, owner_id=OWNER, number=ROOM, name="Family secrets")
    await tg.send(OWNER, "/start", group_id=GROUP)
    assert tg.api.requests == []


async def test_an_invitation_link_in_a_group_is_ignored(tg, session):
    await make_user(session, OWNER, language="eng", first_name="Olga")
    await make_room(session, owner_id=OWNER, number=ROOM, name="Family")
    await tg.send(B, f"/start room_{ROOM}", group_id=GROUP)
    assert tg.api.requests == []
    assert await session.get(User, B) is None


async def test_a_button_pressed_in_a_group_is_only_answered(tg, session):
    await make_user(session, OWNER, language="eng", first_name="Olga")
    await make_room(session, owner_id=OWNER, number=ROOM, name="Family")
    await tg.click(OWNER, f"room_menu_{ROOM}", message_id=1, group_id=GROUP)
    assert [type(method).__name__ for method in tg.api.requests] == ["AnswerCallbackQuery"]


async def test_the_same_start_in_a_private_chat_is_answered(tg, session):
    await make_user(session, OWNER, language="eng", first_name="Olga")
    await tg.send(OWNER, "/start")
    assert tg.messages(OWNER)
