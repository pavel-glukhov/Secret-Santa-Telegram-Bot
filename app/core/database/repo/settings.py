from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.models import Setting

# the address and the phone are deleted this many days after the last game; 0: never
CONTACTS_DAYS = 'contacts_days'
# 1: the owners may set a PIN for their rooms
PIN_ENABLED = 'pin_enabled'
# the wrong room numbers and PINs a user may enter before the pause, and its minutes
JOIN_ATTEMPTS = 'join_attempts'
JOIN_ATTEMPTS_DEFAULT = 5
JOIN_PAUSE = 'join_pause'
JOIN_PAUSE_DEFAULT = 60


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
