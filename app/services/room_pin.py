"""
The PIN of a room. Whoever enters by the room number has to know it; the
invitation link of the room carries a random key instead and lets in at once.
A new PIN comes with a new key: the links given before ask for the PIN.
"""
import hmac
import logging
import secrets

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config.app_config import load_config
from app.core.database.models import Room
from app.core.database.repo.rooms import RoomRepo
from app.core.database.repo.settings import PIN_ENABLED, SettingsRepo
from app.core.encryption import CryptData

logger = logging.getLogger(__name__)


async def pins_are_enabled(session: AsyncSession) -> bool:
    """Whether owners may set a PIN. The PINs that are already set work in any case: no room opens by itself."""
    return bool(await SettingsRepo(session).get_int(PIN_ENABLED))


async def set_pin(session: AsyncSession, room_number: int, pin: str) -> None:
    crypt = CryptData(key=load_config().encryption.key)
    await RoomRepo(session).update(room_number, encrypted_pin=crypt.encrypt(pin), join_key=secrets.token_hex(8))
    logger.info(f'The room [{room_number}] has a new PIN')


async def remove_pin(session: AsyncSession, room_number: int) -> None:
    await RoomRepo(session).update(room_number, encrypted_pin=None, join_key=None)
    logger.info(f'The room [{room_number}] has no PIN any more')


def pin_of(room: Room) -> str | None:
    """None: there is no PIN, or it was encrypted with another key and nobody can enter with it."""
    if not room.has_pin:
        return None
    return CryptData(key=load_config().encryption.key).decrypt_text(room.encrypted_pin)


def is_pin_of(room: Room, pin: str) -> bool:
    expected = pin_of(room)
    return expected is not None and hmac.compare_digest(expected, pin)


def may_enter(room: Room, key: str | None) -> bool:
    """key: from the invitation link, or remembered after the right PIN."""
    if not room.has_pin:
        return True
    return bool(key and room.join_key) and hmac.compare_digest(room.join_key, key)
