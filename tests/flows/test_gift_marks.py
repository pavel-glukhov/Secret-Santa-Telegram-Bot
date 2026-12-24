"""Marks taken back, the tracking number, the question after the gift day, the QR code."""
from datetime import date, timedelta

from app.bot.communication.exchange_reminder import (schedule_exchange_reminder, schedule_missing_followups,
                                                     send_exchange_followup)
from app.bot.handlers.rooms.rooms_general_menu import invitation_url
from app.core.database.models import DELIVERY_IN_PERSON
from app.core.scheduler.operations import EXCHANGE, FOLLOWUP, TaskScheduler, room_task_id
from tests.factories import make_room
from tests.flows.test_gift_status import OWNER, ROOM, U2, U3, _result, _room


async def test_a_gift_marked_as_sent_by_mistake(tg, session):
    await _room(session)
    await tg.click(U2, f"room_track_{ROOM}")
    await tg.send(U2, "RR123456785KZ")
    await tg.click(U2, f"room_menu_{ROOM}")
    assert f"room_gift-sent-undo_{ROOM}" in tg.callback_data(U2)

    await tg.click(U2, f"room_gift-sent-undo_{ROOM}")

    result = await _result(session, U2)
    assert result.sent_at is None and result.tracking is None
    assert "отметил отправку по ошибке" in tg.last_text(U3)
    assert f"room_gift-sent_{ROOM}" in tg.callback_data(U2)


async def test_a_gift_marked_as_received_by_mistake(tg, session):
    await _room(session)
    await tg.click(U3, f"room_gift-received_{ROOM}")
    assert f"room_gift-received-undo_{ROOM}" in tg.callback_data(U3)

    await tg.click(U3, f"room_gift-received-undo_{ROOM}")

    assert (await _result(session, U2)).received_at is None
    assert "by mistake" in tg.last_text(U2)


async def test_marks_that_have_consequences_stay(tg, session):
    await _room(session)
    await tg.click(U2, f"room_gift-sent_{ROOM}")
    await tg.click(U3, f"room_gift-received_{ROOM}")
    await tg.click(U2, f"room_gift-sent-undo_{ROOM}")
    assert (await _result(session, U2)).sent_at is not None, "the recipient has the gift"

    await tg.click(U3, f"room_thank-santa_{ROOM}")
    await tg.click(U3, f"room_gift-received-undo_{ROOM}")
    assert (await _result(session, U2)).received_at is not None, "the Santa was thanked"


async def test_the_recipient_gets_the_tracking_number_but_not_the_name(tg, session):
    await _room(session)
    await tg.click(U2, f"room_track_{ROOM}")
    await tg.send(U2, "https://post.kz/boris")
    assert "doesn't look like" in tg.last_text(U2)
    assert (await _result(session, U2)).tracking is None

    await tg.send(U2, " rr 123456785 kz ")

    result = await _result(session, U2)
    assert result.tracking == "RR 123456785 KZ" and result.sent_at is not None
    assert "RR 123456785 KZ" in tg.last_text(U3) and "Boris" not in tg.last_text(U3)
    assert await tg.state(U2) is None
    await tg.click(U3, f"room_menu_{ROOM}")
    assert "RR 123456785 KZ" in tg.last_text(U3)


async def test_no_tracking_number_in_person_or_after_the_receipt(tg, session):
    await _room(session)
    await tg.click(U3, f"room_gift-received_{ROOM}")
    await tg.click(U2, f"room_track_{ROOM}")
    assert await tg.state(U2) is None


async def test_no_tracking_number_for_gifts_in_person(tg, session):
    await _room(session, delivery_mode=DELIVERY_IN_PERSON)
    await tg.click(U2, f"room_menu_{ROOM}")
    assert f"room_track_{ROOM}" not in tg.callback_data(U2)


async def test_after_the_gift_day_those_without_a_gift_are_asked(tg, session):
    day = date.today() - timedelta(days=1)
    await _room(session, exchange_date=day)
    await tg.click(U3, f"room_gift-received_{ROOM}")
    before = len(tg.messages(U3))

    await send_exchange_followup(ROOM, day.isoformat())

    assert "Has your gift come?" in tg.last_text(U2)
    assert f"room_gift-received_{ROOM}" in tg.callback_data(U2)
    assert len(tg.messages(U3)) == before, "this gift has come"
    summary = tg.last_text(OWNER)
    assert "Boris" in summary and "Olga" in summary and "Vera" not in summary


async def test_nothing_is_asked_when_the_day_changed(tg, session):
    await _room(session, exchange_date=date.today())
    await send_exchange_followup(ROOM, (date.today() - timedelta(days=3)).isoformat())
    assert tg.messages(U2) == [] and tg.messages(OWNER) == []


async def test_the_question_is_scheduled_and_removed_with_the_day(tg, session):
    day = date.today() + timedelta(days=10)
    schedule_exchange_reminder(ROOM, day, "Asia/Almaty")
    task = TaskScheduler().get_task(room_task_id(ROOM, FOLLOWUP))
    assert task.next_run_time.date() == day + timedelta(days=1) and task.next_run_time.hour == 12
    TaskScheduler().remove_room_tasks(ROOM)
    assert TaskScheduler().get_all_tasks() == []


async def test_a_day_chosen_before_the_upgrade_gets_the_question(tg, session):
    await _room(session, exchange_date=date.today() + timedelta(days=5))
    await make_room(session, owner_id=OWNER, number=ROOM + 1, exchange_date=date.today() - timedelta(days=30))
    await schedule_missing_followups()
    await schedule_missing_followups()
    assert [task.id for task in TaskScheduler().get_all_tasks()] == [room_task_id(ROOM, FOLLOWUP)]
    assert TaskScheduler().get_task(room_task_id(ROOM, EXCHANGE)) is None


async def test_the_owner_gets_the_invitation_as_a_qr_code(tg, session):
    await _room(session, drawn=False)
    await tg.click(OWNER, f"room_menu_{ROOM}")
    assert f"room_qr_{ROOM}" in tg.callback_data(OWNER)

    await tg.click(OWNER, f"room_qr_{ROOM}")

    (photo,) = [r for r in tg.api.requests if type(r).__name__ == "SendPhoto"]
    assert photo.photo.data.startswith(b"\x89PNG") and invitation_url(ROOM) in photo.caption
    await tg.click(U2, f"room_qr_{ROOM}")
    assert len([r for r in tg.api.requests if type(r).__name__ == "SendPhoto"]) == 1, "for the owner only"
