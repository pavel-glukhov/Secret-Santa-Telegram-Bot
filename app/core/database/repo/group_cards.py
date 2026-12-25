from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.models import GroupCard, Room


class GroupCardRepo:
    """The invitations the bot posted in groups: one per room and group."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def save(self, room_id: int, chat_id: int, message_id: int, language: str | None, shown: str) -> int | None:
        """Store the card just posted; returns the message of the card it replaces in this group."""
        card = (await self.session.execute(
            select(GroupCard).filter_by(room_id=room_id, chat_id=chat_id))).scalar_one_or_none()
        replaced = card.message_id if card else None
        if card is None:
            card = GroupCard(room_id=room_id, chat_id=chat_id)
            self.session.add(card)
        card.message_id, card.language, card.shown = message_id, language, shown
        await self.session.commit()
        return replaced

    async def cards(self, room_number: int | None = None) -> list[tuple[GroupCard, Room | None]]:
        """Every card, or those of one room, with its room (None: the room was deleted)."""
        query = select(GroupCard, Room).outerjoin(Room, Room.id == GroupCard.room_id).order_by(GroupCard.id)
        if room_number is not None:
            query = query.where(Room.number == room_number)
        return [(card, room) for card, room in (await self.session.execute(query)).all()]

    async def set_shown(self, card: GroupCard, shown: str) -> None:
        card.shown = shown
        await self.session.commit()

    async def delete(self, card: GroupCard) -> None:
        await self.session.delete(card)
        await self.session.commit()
