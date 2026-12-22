"""CreateRoom flow details: serializable FSM data, a lost prompt, the room limit."""
import json

from app.bot.states.rooms_states import CreateRoom
from tests.factories import make_room, make_user, member_ids

OWNER = 1001


async def _start(tg, session):
    await make_user(session, OWNER, language="eng")
    await tg.click(OWNER, "menu_create_new_room")


async def test_fsm_data_stays_json_serializable(tg, session):
    """Only plain values in the FSM data: required by RedisStorage."""
    await _start(tg, session)
    for answer in ("Family", "100"):
        json.dumps(await tg.data(OWNER))
        await tg.send(OWNER, answer)
    json.dumps(await tg.data(OWNER))


async def test_deleted_prompt_is_replaced_by_a_new_message(tg, session):
    await _start(tg, session)
    prompt = tg.last_message(OWNER)
    tg.api.bot_messages.pop((OWNER, prompt.message_id))  # the user deleted the prompt
    await tg.send(OWNER, "Family")

    assert await tg.state(OWNER) == CreateRoom.waiting_for_room_budget.state
    assert tg.last_message(OWNER).message_id != prompt.message_id
    assert "Family" in tg.last_text(OWNER)
    new_prompt = tg.last_message(OWNER).message_id
    await tg.send(OWNER, "100")
    assert tg.last_message(OWNER).message_id == new_prompt, "the new message is edited at the next step"
    assert tg.last_message(OWNER).method == "EditMessageText"


async def test_room_limit_is_checked_again_when_the_room_is_created(tg, session):
    await make_user(session, OWNER, language="eng")
    await make_room(session, owner_id=OWNER, number=100001)
    await make_room(session, owner_id=OWNER, number=100002)
    await tg.click(OWNER, "menu_create_new_room")
    await tg.send(OWNER, "Family")
    await tg.send(OWNER, "100")
    await tg.click(OWNER, "create_delivery_mail")
    await tg.click(OWNER, "create_owner_plays")
    await make_room(session, owner_id=OWNER, number=100003)  # e.g. received by an owner transfer

    await tg.send(OWNER, "Socks")
    assert await tg.state(OWNER) is None
    assert tg.callback_data(OWNER) == ["root_menu"]
    from sqlalchemy import func, select
    from app.core.database.models import Room
    assert (await session.execute(select(func.count()).select_from(Room))).scalar() == 3
