"""Room menu, settings FSMs (name, budget, owner, delete), members, leave, activate."""
from datetime import datetime, timedelta

from app.bot.states.rooms_states import (ChangeBudget, ChangeOwner,
                                         ChangeRoomName, DeleteRoom)
from app.core.scheduler.operations import TaskScheduler
from tests.factories import (get_room, make_room, make_user, member_ids,
                             wish_of)

OWNER = 1001
MEMBER = 2002
OTHER = 3003
ROOM = 456789


async def _setup(session, **room_fields):
    await make_user(session, OWNER, language="eng", username="owner")
    await make_user(session, MEMBER, language="eng", username="member", first_name="Bob", last_name="Smith")
    await make_user(session, OTHER, language="eng", username="other")
    await make_room(session, owner_id=OWNER, number=ROOM, name="Family", budget="100",
                    members=(MEMBER,), wishes={OWNER: "Socks", MEMBER: "Tea"}, **room_fields)


# --- room menu --------------------------------------------------------------

async def test_owner_room_menu(tg, session):
    await _setup(session)
    await tg.click(OWNER, f"room_menu_{ROOM}")
    data = tg.callback_data(OWNER)
    for cb in (f"room_start-game_{ROOM}", f"room_member-list_{ROOM}", f"room_config_{ROOM}",
               f"room_show-wish_{ROOM}", "root_menu"):
        assert cb in data
    assert f"room_exit_{ROOM}" not in data
    assert f"start=room_{ROOM}" in tg.last_text(OWNER)


async def test_member_room_menu(tg, session):
    await _setup(session)
    await tg.click(MEMBER, f"room_menu_{ROOM}")
    data = tg.callback_data(MEMBER)
    assert set(data) == {f"room_show-wish_{ROOM}", f"room_exit_{ROOM}", "root_menu"}


async def test_room_menu_for_deleted_room_does_not_crash(tg, session):
    """Old messages keep buttons of rooms that were deleted meanwhile."""
    await _setup(session)
    await tg.click(MEMBER, "room_menu_999999")
    assert tg.messages(MEMBER)


async def test_room_menu_shows_scheduled_draw(tg, session):
    await _setup(session)
    TaskScheduler().add_task(task_func=print, date_time=datetime.now() + timedelta(days=3), task_id=ROOM)
    await tg.click(OWNER, f"room_menu_{ROOM}")
    assert f"room_start-game_{ROOM}" in tg.callback_data(OWNER)


# --- members --------------------------------------------------------------

async def test_member_list(tg, session):
    await _setup(session)
    await tg.click(OWNER, f"room_member-list_{ROOM}")
    text = tg.last_text(OWNER)
    assert "@owner" in text and "@member - Bob Smith" in text


async def test_member_list_with_user_without_first_name(tg, session):
    await _setup(session)
    await make_user(session, 4004, first_name=None, username="nofirst")
    from app.core.database.repo.rooms import RoomRepo
    await RoomRepo(session).add_member(4004, ROOM, "x")
    await tg.click(OWNER, f"room_member-list_{ROOM}")
    assert "None" not in tg.last_text(OWNER)


# --- change name ------------------------------------------------------------

async def test_change_room_name(tg, session):
    await _setup(session)
    await tg.click(OWNER, f"room_config_{ROOM}")
    assert f"room_change-name_{ROOM}" in tg.callback_data(OWNER)

    await tg.click(OWNER, f"room_change-name_{ROOM}")
    assert await tg.state(OWNER) == ChangeRoomName.waiting_for_room_name.state
    await tg.send(OWNER, "x" * 17)
    assert await tg.state(OWNER) == ChangeRoomName.waiting_for_room_name.state
    await tg.send(OWNER, "New name")
    assert await tg.state(OWNER) is None
    assert (await get_room(session, ROOM)).name == "New name"


# --- change budget --------------------------------------------------------

async def test_change_budget(tg, session):
    await _setup(session)
    await tg.click(OWNER, f"room_change-budget_{ROOM}")
    assert await tg.state(OWNER) == ChangeBudget.waiting_for_budget.state
    await tg.send(OWNER, "9" * 17)
    assert await tg.state(OWNER) == ChangeBudget.waiting_for_budget.state
    await tg.send(OWNER, "2000")
    assert await tg.state(OWNER) is None
    assert (await get_room(session, ROOM)).budget == "2000"


# --- change owner ---------------------------------------------------------

async def test_change_owner_to_member(tg, session):
    await _setup(session)
    await tg.click(OWNER, f"room_change-owner_{ROOM}")
    assert await tg.state(OWNER) == ChangeOwner.waiting_for_owner_name.state
    await tg.send(OWNER, "member")
    assert await tg.state(OWNER) is None
    assert (await get_room(session, ROOM)).owner_id == MEMBER
    assert "member" in tg.last_text(OWNER), "confirmation must name the new owner"
    lang_prompt_start = "Do you want to transfer room ownership?"
    assert not tg.last_text(OWNER).startswith(lang_prompt_start), \
        "after the transfer the bot must confirm it, not repeat the question"


async def test_change_owner_to_non_member_is_refused(tg, session):
    await _setup(session)
    await tg.click(OWNER, f"room_change-owner_{ROOM}")
    await tg.send(OWNER, "other")
    assert (await get_room(session, ROOM)).owner_id == OWNER
    from app.bot.languages.loader import language_return_dataclass
    from app.core.redis import get_redis_client
    lang = await language_return_dataclass(get_redis_client(), "eng")
    assert tg.last_text(OWNER) in (lang.messages.rooms_menu.change_owner.error,
                                   lang.messages.rooms_menu.change_owner.user_is_not_exist)


async def test_change_owner_unknown_user(tg, session):
    await _setup(session)
    await tg.click(OWNER, f"room_change-owner_{ROOM}")
    await tg.send(OWNER, "nobody")
    assert (await get_room(session, ROOM)).owner_id == OWNER


# --- delete ---------------------------------------------------------------

async def test_delete_room_requires_confirm_word(tg, session):
    await _setup(session)
    await tg.click(OWNER, f"room_delete_{ROOM}")
    assert await tg.state(OWNER) == DeleteRoom.waiting_conformation.state
    await tg.send(OWNER, "yes")
    assert await tg.state(OWNER) == DeleteRoom.waiting_conformation.state
    assert await get_room(session, ROOM) is not None

    await tg.send(OWNER, "CONFIRM")
    assert await tg.state(OWNER) is None
    assert await get_room(session, ROOM) is None
    assert await member_ids(session, ROOM) == set()


async def test_delete_room_removes_scheduled_draw(tg, session):
    await _setup(session)
    TaskScheduler().add_task(task_func=print, date_time=datetime.now() + timedelta(days=3), task_id=ROOM)
    await tg.click(OWNER, f"room_delete_{ROOM}")
    await tg.send(OWNER, "confirm")
    assert await get_room(session, ROOM) is None
    assert TaskScheduler().get_task(ROOM) is None, "draw of a deleted room must not stay scheduled"


async def test_sticker_while_confirming_deletion(tg, session):
    await _setup(session)
    await tg.click(OWNER, f"room_delete_{ROOM}")
    await tg.send_sticker(OWNER)
    assert await tg.state(OWNER) == DeleteRoom.waiting_conformation.state


async def test_sticker_outside_any_state_is_ignored(tg, session):
    await _setup(session)
    await tg.send_sticker(OWNER)


# --- leave ------------------------------------------------------------------

async def test_member_leaves_room(tg, session):
    await _setup(session)
    await tg.click(MEMBER, f"room_exit_{ROOM}")
    assert await member_ids(session, ROOM) == {OWNER}
    assert await wish_of(session, MEMBER, ROOM) is None


async def test_owner_cannot_leave_own_room(tg, session):
    """The owner has no 'leave' button; a forged callback must not orphan the room."""
    await _setup(session)
    await tg.click(OWNER, f"room_exit_{ROOM}")
    assert OWNER in await member_ids(session, ROOM)


# --- closed room / activate -----------------------------------------------

async def test_closed_room_without_results_offers_owner_activation(tg, session):
    await _setup(session, is_closed=True)
    await tg.click(OWNER, f"room_menu_{ROOM}")
    assert f"room_activate_{ROOM}" in tg.callback_data(OWNER)
    await tg.click(MEMBER, f"room_menu_{ROOM}")
    assert f"room_activate_{ROOM}" not in tg.callback_data(MEMBER)


async def test_activate_room(tg, session):
    await _setup(session, is_closed=True)
    await tg.click(OWNER, f"room_activate_{ROOM}")
    assert (await get_room(session, ROOM)).is_closed is False
