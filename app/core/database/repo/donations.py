from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.models import Donation


class DonationRepo:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def add(self, user_id: int, amount: int, currency: str, telegram_charge_id: str) -> bool:
        """Store a payment; False when it is stored already (Telegram sent the update twice)."""
        if await self.get(telegram_charge_id):
            return False
        self.session.add(Donation(user_id=user_id, amount=amount, currency=currency,
                                  telegram_charge_id=telegram_charge_id))
        try:
            await self.session.commit()
        except IntegrityError:
            await self.session.rollback()
            return False
        return True

    async def get(self, telegram_charge_id: str) -> Donation | None:
        result = await self.session.execute(
            select(Donation).where(Donation.telegram_charge_id == telegram_charge_id))
        return result.scalar_one_or_none()

    async def mark_refunded(self, donation: Donation) -> None:
        donation.refunded_at = datetime.now(timezone.utc)
        await self.session.commit()
