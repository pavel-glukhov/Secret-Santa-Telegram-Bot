"""
Donations in Telegram Stars: "Support the project" in About and /donate, an
invoice for 50, 100, 250 or 500 Stars, the payment stored and the
administrator told. /paysupport answers questions about payments (Telegram
asks every bot that takes payments for it); an administrator refunds a
payment with /refund <charge id>.
"""
import logging

from aiogram import Bot, F, Router, types
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandObject
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.communication.telegram_messaging import safe_send_message
from app.bot.filters.admin import IsAdmin
from app.bot.formatting import format_html
from app.bot.handlers.formatters import get_full_name
from app.bot.keyboards.common import generate_inline_keyboard
from app.bot.languages.loader import language_return_dataclass
from app.bot.languages.schemes import TranslationMainSchema
from app.core.config.app_config import load_config
from app.core.database.models import Donation, User
from app.core.database.repo.admin_log import AdminLogRepo
from app.core.database.repo.donations import DonationRepo
from app.core.redis import get_redis_client

logger = logging.getLogger(__name__)
router = Router()

CURRENCY = 'XTR'
AMOUNTS = (50, 100, 250, 500)
PAYLOAD = 'donate:{amount}'


def parse_payload(payload: str) -> int | None:
    """The amount of a donation invoice of this bot, or None."""
    prefix, _, amount = payload.partition(':')
    if prefix != 'donate' or not amount.isdigit() or int(amount) not in AMOUNTS:
        return None
    return int(amount)


@router.callback_query(F.data == 'menu_donate')
@router.message(Command('donate'))
async def donate(event: types.Message | types.CallbackQuery, lang: TranslationMainSchema):
    texts = lang.messages.donate
    buttons = {format_html(texts.amount_button, amount=amount): f'donate_{amount}' for amount in AMOUNTS}
    buttons[lang.buttons.return_back_button] = 'menu_about_game'
    keyboard = generate_inline_keyboard(buttons)
    if isinstance(event, types.CallbackQuery):
        await event.message.edit_text(text=texts.choose, reply_markup=keyboard)
    else:
        await event.answer(text=texts.choose, reply_markup=keyboard)


@router.callback_query(F.data.startswith('donate_'))
async def send_invoice(callback: types.CallbackQuery, bot: Bot, lang: TranslationMainSchema):
    amount = parse_payload(f"donate:{callback.data.removeprefix('donate_')}")
    if amount is None:
        return
    texts = lang.messages.donate
    await bot.send_invoice(
        chat_id=callback.from_user.id,
        title=texts.invoice_title,
        description=format_html(texts.invoice_description, amount=amount),
        payload=PAYLOAD.format(amount=amount),
        currency=CURRENCY,
        prices=[types.LabeledPrice(label=texts.invoice_label, amount=amount)],
    )


@router.pre_checkout_query()
async def pre_checkout(query: types.PreCheckoutQuery, lang: TranslationMainSchema):
    """Telegram waits for the answer 10 seconds: only the invoice itself is checked."""
    amount = parse_payload(query.invoice_payload)
    if amount is None or query.currency != CURRENCY or query.total_amount != amount:
        logger.warning(f'A payment of [ID:{query.from_user.id}] was refused: {query.invoice_payload} '
                       f'{query.total_amount} {query.currency}')
        return await query.answer(ok=False, error_message=lang.messages.donate.checkout_error)
    await query.answer(ok=True)


@router.message(F.successful_payment)
async def successful_payment(message: types.Message, session: AsyncSession, lang: TranslationMainSchema):
    payment = message.successful_payment
    user = message.from_user
    stored = await DonationRepo(session).add(user.id, payment.total_amount, payment.currency,
                                             payment.telegram_payment_charge_id)
    if not stored:
        return  # the same payment again
    logger.info(f'Donation of {payment.total_amount} {payment.currency} from [ID:{user.id}]')
    await message.answer(text=format_html(lang.messages.donate.thanks, amount=payment.total_amount),
                         reply_markup=generate_inline_keyboard({lang.buttons.menu: 'start_menu'}))
    await _tell_admin(session, user, payment)


async def _tell_admin(session: AsyncSession, user: types.User, payment: types.SuccessfulPayment) -> None:
    admin_chat_id = load_config().bot.admin_chat_id
    if not admin_chat_id or not admin_chat_id.strip().lstrip('-').isdigit():
        return
    admin_id = int(admin_chat_id)
    admin = await session.get(User, admin_id)
    lang = await language_return_dataclass(get_redis_client(), admin.language if admin else None)
    donor = await session.get(User, user.id)
    name = ((get_full_name(donor) if donor else None)
            or ' '.join(p for p in (user.first_name, user.last_name) if p) or str(user.id))
    await safe_send_message(admin_id, format_html(
        lang.messages.donate.admin_notice, amount=payment.total_amount, name=name, user_id=user.id,
        charge_id=payment.telegram_payment_charge_id))


@router.message(Command('paysupport'))
async def pay_support(message: types.Message, lang: TranslationMainSchema):
    await message.answer(text=format_html(lang.messages.donate.paysupport,
                                          support_account=load_config().support_account))


@router.message(Command('refund'), IsAdmin())
async def refund(message: types.Message, command: CommandObject, bot: Bot, session: AsyncSession,
                 lang: TranslationMainSchema):
    texts = lang.messages.donate
    charge_id = (command.args or '').strip()
    if not charge_id:
        return await message.answer(text=texts.refund_usage)
    donation = await DonationRepo(session).get(charge_id)
    if donation is None:
        return await message.answer(text=texts.refund_not_found)
    if donation.refunded_at is not None:
        return await message.answer(text=texts.refund_already)
    if donation.user_id is None:
        return await message.answer(text=texts.refund_not_found)
    try:
        await refund_donation(bot, session, donation, message.from_user.id)
    except TelegramAPIError as e:
        return await message.answer(text=format_html(texts.refund_failed, error=str(e)))
    donor = await session.get(User, donation.user_id)
    name = (get_full_name(donor) if donor else None) or str(donation.user_id)
    await message.answer(text=format_html(texts.refund_done, amount=donation.amount, name=name))
    await tell_donor_about_refund(donor, donation.amount)


async def refund_donation(bot: Bot, session: AsyncSession, donation: Donation, admin_id: int) -> None:
    """Return the Stars and mark the donation; TelegramAPIError when Telegram refuses."""
    charge_id = donation.telegram_charge_id
    try:
        await bot.refund_star_payment(user_id=donation.user_id, telegram_payment_charge_id=charge_id)
    except TelegramAPIError as e:
        logger.warning(f'The refund of {charge_id} failed: {e}')
        raise
    await DonationRepo(session).mark_refunded(donation)
    await AdminLogRepo(session).add(admin_id, 'refund', donation.user_id, f'{donation.amount} Stars')
    logger.info(f'Donation {charge_id} of [ID:{donation.user_id}] was refunded by [ID:{admin_id}]')


async def tell_donor_about_refund(donor: User | None, amount: int) -> None:
    if donor is None:
        return
    lang = await language_return_dataclass(get_redis_client(), donor.language)
    await safe_send_message(donor.user_id, format_html(lang.messages.donate.refunded_notice, amount=amount))
