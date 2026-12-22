"""Donations in Telegram Stars: the invoice, the checkout, the payment, the refund, the totals."""
import pytest
from sqlalchemy import select

from app.bot.handlers.donate import AMOUNTS, parse_payload
from app.core.config.app_config import load_config
from app.core.database.models import Donation
from tests.factories import make_user

ADMIN, U1 = 1001, 2001
CHARGE = "stxAbC123"


@pytest.fixture(autouse=True)
def admin_chat(monkeypatch):
    monkeypatch.setattr(load_config().bot, "admin_chat_id", str(ADMIN))


@pytest.fixture
async def users(session):
    await make_user(session, ADMIN, language="eng")
    await make_user(session, U1, language="ru", first_name="Alice")


def requests(tg, name):
    return [r for r in tg.api.requests if type(r).__name__ == name]


async def pay(tg, user_id=U1, amount=100, charge=CHARGE):
    return await tg.send(user_id, successful_payment={
        "currency": "XTR", "total_amount": amount, "invoice_payload": f"donate:{amount}",
        "telegram_payment_charge_id": charge, "provider_payment_charge_id": ""})


async def checkout(tg, user_id=U1, amount=100, payload=None, currency="XTR"):
    user = tg._get_user(user_id)
    await tg._feed({"pre_checkout_query": {
        "id": "q1", "from": user.as_json(), "currency": currency, "total_amount": amount,
        "invoice_payload": payload or f"donate:{amount}"}})
    return requests(tg, "AnswerPreCheckoutQuery")[-1]


async def donations(session):
    session.expire_all()
    return list((await session.execute(select(Donation))).scalars().all())


async def test_about_leads_to_the_amounts(tg, users):
    await tg.click(U1, "menu_about_game")
    assert "menu_donate" in tg.callback_data(U1)

    await tg.click(U1, "menu_donate")

    assert "Поддержать проект" in tg.last_text(U1)
    assert [f"donate_{a}" for a in AMOUNTS] == [d for d in tg.callback_data(U1) if d.startswith("donate_")]


async def test_an_invoice_in_stars(tg, users):
    await tg.send(U1, "/donate")
    await tg.click(U1, "donate_250")

    (invoice,) = requests(tg, "SendInvoice")
    assert invoice.currency == "XTR" and invoice.payload == "donate:250"
    assert [p.amount for p in invoice.prices] == [250]
    assert not invoice.provider_token, "Stars need no payment provider"


async def test_an_unknown_amount_gets_no_invoice(tg, users):
    await tg.send(U1, "/donate")
    await tg.click(U1, "donate_7")
    assert requests(tg, "SendInvoice") == []


async def test_the_checkout_accepts_only_our_invoices(tg, users):
    assert (await checkout(tg)).ok is True
    for bad in (dict(payload="donate:7", amount=7), dict(payload="other:100"), dict(currency="USD"),
                dict(payload="donate:100", amount=50)):
        answer = await checkout(tg, **bad)
        assert answer.ok is False and "/donate" in answer.error_message, bad


async def test_a_payment_is_stored_thanked_and_reported(tg, users, session):
    await pay(tg)

    (donation,) = await donations(session)
    assert (donation.user_id, donation.amount, donation.currency) == (U1, 100, "XTR")
    assert donation.telegram_charge_id == CHARGE
    assert "Спасибо" in tg.last_text(U1) and "100" in tg.last_text(U1)
    notice = tg.last_text(ADMIN)
    assert "100 Stars from Alice" in notice and f"/refund {CHARGE}" in notice


async def test_the_same_payment_twice_is_stored_once(tg, users, session):
    await pay(tg)
    await pay(tg)
    assert len(await donations(session)) == 1
    assert len([m for m in tg.messages(ADMIN) if "Donation" in m.text]) == 1


async def test_pay_support(tg, users):
    await tg.send(U1, "/paysupport")
    assert "@support_account" in tg.last_text(U1)


async def test_the_admin_refunds_a_payment(tg, users, session):
    await pay(tg)

    await tg.send(ADMIN, f"/refund {CHARGE}")

    (refund,) = requests(tg, "RefundStarPayment")
    assert (refund.user_id, refund.telegram_payment_charge_id) == (U1, CHARGE)
    assert "Refunded: 100 Stars to Alice" in tg.last_text(ADMIN)
    assert "возвращён" in tg.last_text(U1)
    (donation,) = await donations(session)
    assert donation.refunded_at is not None

    await tg.send(ADMIN, f"/refund {CHARGE}")
    assert "refunded already" in tg.last_text(ADMIN)
    assert len(requests(tg, "RefundStarPayment")) == 1


async def test_refund_needs_a_known_charge(tg, users):
    await tg.send(ADMIN, "/refund")
    assert "Usage" in tg.last_text(ADMIN)
    await tg.send(ADMIN, "/refund nope")
    assert "No payment" in tg.last_text(ADMIN)


async def test_only_an_admin_refunds(tg, users, session):
    await pay(tg)
    await tg.send(U1, f"/refund {CHARGE}")
    assert requests(tg, "RefundStarPayment") == []
    assert (await donations(session))[0].refunded_at is None


async def test_stats_count_the_stars_without_the_refunded(tg, users, session):
    await pay(tg, amount=100, charge="c1")
    await pay(tg, amount=50, charge="c2")
    await tg.send(ADMIN, "/refund c2")

    await tg.send(ADMIN, "/stats")

    assert "Donations: <b>100</b> Stars · payments 1" in tg.last_text(ADMIN)


def test_parse_payload():
    assert parse_payload("donate:500") == 500
    assert parse_payload("donate:501") is None
    assert parse_payload("donate:") is None
    assert parse_payload("gift:50") is None
