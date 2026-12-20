"""Usernames follow Telegram: owner transfer finds the user by the current one."""
from tests.factories import get_room, get_user, make_room, make_user

OWNER, MEMBER, OTHER = 1001, 2002, 3003
ROOM = 456333


async def _setup(session):
    await make_user(session, OWNER, language="eng", username="owner")
    await make_user(session, MEMBER, language="eng", username="oldname")
    await make_user(session, OTHER, language="eng", username="newname")  # stale copy
    await make_room(session, owner_id=OWNER, number=ROOM, name="Family", members=(MEMBER,))


async def test_changed_username_is_stored_and_stale_copy_cleared(tg, session):
    await _setup(session)
    tg.user(MEMBER, username="newname")
    await tg.click(MEMBER, "root_menu")
    assert (await get_user(session, MEMBER)).username == "newname"
    assert (await get_user(session, OTHER)).username is None


async def test_owner_transfer_by_current_username(tg, session):
    await _setup(session)
    tg.user(MEMBER, username="newname")
    await tg.click(MEMBER, "root_menu")

    await tg.click(OWNER, f"room_change-owner_{ROOM}")
    await tg.send(OWNER, "@NewName")  # usernames are case-insensitive
    assert (await get_room(session, ROOM)).owner_id == MEMBER
