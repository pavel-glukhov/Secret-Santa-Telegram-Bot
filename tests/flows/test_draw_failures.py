"""
A draw that meets a failure: details that cannot be read, exclusions that
cannot be kept, the database or the bot itself going down in the middle.
"""
import asyncio

import pytest
from aiogram.methods import SendMessage
from cryptography.fernet import Fernet

from app.bot.communication.result_mailing import send_result_of_game
from app.bot.readiness import ADDRESS, missing_details
from app.core.config.app_config import load_config
from app.core.database.repo.exclusions import ExclusionRepo
from app.core.database.repo.rooms import RoomRepo
from app.core.encryption import CryptData
from tests.factories import game_results, make_room, make_user

A, B, C, D = 1001, 2002, 3003, 4004
PLAYERS = (A, B, C, D)
ROOM = 790457


async def _room(session, **fields):
    crypt = CryptData(load_config().encryption.key)
    for uid in PLAYERS:
        await make_user(session, uid, language="eng", last_name=None, encrypted_address=crypt.encrypt(f"street {uid}"),
                        encrypted_number=crypt.encrypt(f"+{uid}"))
    return await make_room(session, owner_id=A, number=ROOM, name="Family", members=(B, C, D),
                           wishes={uid: f"wish of {uid}" for uid in PLAYERS}, **fields)


def _results(tg, user_id) -> list[str]:
    return [m.text for m in tg.messages(user_id) if "wish of" in m.text]


async def test_an_address_that_cannot_be_decrypted_does_not_stop_the_draw(tg, session):
    await _room(session)
    stranger = await make_user(session, 5005, language="eng")
    stranger.encrypted_address = CryptData(Fernet.generate_key()).encrypt("another key")
    session.add(stranger)
    await session.commit()
    await RoomRepo(session).add_member(user_id=5005, room_number=ROOM, user_wish="wish of 5005")

    await send_result_of_game(room_number=ROOM)

    assert all(len(_results(tg, uid)) == 1 for uid in (*PLAYERS, 5005))


async def test_an_address_that_cannot_be_decrypted_is_asked_for_again(session):
    user = await make_user(session, A, encrypted_address=CryptData(Fernet.generate_key()).encrypt("another key"),
                           encrypted_number=CryptData(load_config().encryption.key).encrypt("+1"))
    assert user.get_address() is None
    assert missing_details(user, "wish") == [ADDRESS]


async def test_the_owner_is_told_that_the_exclusions_were_not_kept(tg, session):
    await _room(session)
    # possible with four players, but D cannot be reached and three always neighbour each other
    await ExclusionRepo(session).add(ROOM, A, B)
    tg.api.blocked.add(D)

    await send_result_of_game(room_number=ROOM)

    assert len(await game_results(session, ROOM)) == 3
    assert any("exclusions" in m.text for m in tg.messages(A))
    assert not any("exclusions" in m.text for uid in (B, C) for m in tg.messages(uid))


async def test_the_owner_is_not_told_about_exclusions_that_were_kept(tg, session):
    await _room(session)
    await ExclusionRepo(session).add(ROOM, A, B)
    await send_result_of_game(room_number=ROOM)
    assert not any("exclusions" in m.text for m in tg.messages(A))


async def test_a_mailing_cut_off_is_finished_by_the_next_run(tg, session, monkeypatch):
    """The process dies after two of the four results: the others are sent, nobody gets a second one."""
    await _room(session)
    request, sent = tg.api.make_request, 0

    async def dies_after_two(bot, method, timeout=None):
        nonlocal sent
        if isinstance(method, SendMessage):
            sent += 1
            if sent > 2:
                await asyncio.Event().wait()
        return await request(bot, method, timeout)

    monkeypatch.setattr(tg.api, "make_request", dies_after_two)
    draw = asyncio.create_task(send_result_of_game(room_number=ROOM))
    await asyncio.sleep(1)
    draw.cancel()
    with pytest.raises(asyncio.CancelledError):
        await draw
    assert sum(len(_results(tg, uid)) for uid in PLAYERS) == 2
    before = await game_results(session, ROOM)

    monkeypatch.setattr(tg.api, "make_request", request)
    await send_result_of_game(room_number=ROOM)

    assert [len(_results(tg, uid)) for uid in PLAYERS] == [1, 1, 1, 1]
    assert sorted(await game_results(session, ROOM)) == sorted(before), "the pairs stay the same"

    await send_result_of_game(room_number=ROOM)
    assert [len(tg.messages(uid)) for uid in PLAYERS] == [1, 1, 1, 1], "a finished draw is not mailed again"
