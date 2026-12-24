from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.models import Setting

# the address and the phone are deleted this many days after the last game; 0: never
CONTACTS_DAYS = 'contacts_days'


class SettingsRepo:
    """Settings changed in the admin panel."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_int(self, key: str, default: int = 0) -> int:
        setting = await self.session.get(Setting, key)
        return int(setting.value) if setting else default

    async def set(self, key: str, value: object) -> None:
        await self.session.merge(Setting(key=key, value=str(value)))
        await self.session.commit()
