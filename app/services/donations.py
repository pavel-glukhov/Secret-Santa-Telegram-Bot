"""The refund of a donation in Telegram Stars: by /refund in the bot or in the admin panel."""
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.communication.telegram_messaging import safe_send_message
from app.bot.formatting import format_html
from app.bot.languages.loader import translation
from app.core.database.models import Donation, User
from app.core.database.repo.admin_log import AdminLogRepo
from app.core.database.repo.donations import DonationRepo

logger = logging.getLogger(__name__)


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
    lang = translation(donor.language)
    await safe_send_message(donor.user_id, format_html(lang.messages.donate.refunded_notice, amount=amount))
