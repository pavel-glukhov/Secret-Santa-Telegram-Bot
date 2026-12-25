"""
Server-side access checks for room actions.

Callback data is sent by the client and must not be trusted: a callback for
any room can be produced without the bot ever showing such a button. Every
room action is therefore guarded by RoomAccess.

The room number is taken from the callback data (``..._<room_number>``) or,
for messages sent during an FSM flow, from the ``room_number`` stored in the
FSM data by the callback that started the flow. Buttons shown inside a flow
(e.g. calendar days) whose data does not end with the room number use
``room_from_state=True``.
"""
import logging
import re
from typing import Literal

from aiogram import F
from aiogram.filters import Filter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.validation import parse_room_number as parse_room_number_text
from app.core.database.repo.game_result import GameResultRepo
from app.core.database.repo.rooms import RoomRepo

logger = logging.getLogger(__name__)

Role = Literal['owner', 'member', 'participant']


def room_action(action: str):
    """Callback filter for ``room_<action>_<room number>`` and nothing else.

    A prefix match would also take any other action starting with the same
    text, and callback data with extra parts before the room number.
    """
    return F.data.regexp(rf'^room_{re.escape(action)}_[0-9]+$')


def parse_room_number(callback_data: str | None) -> int | None:
    """Room number is the trailing ``_<digits>`` part of callback data."""
    if not callback_data or '_' not in callback_data:
        return None
    return parse_room_number_text(callback_data.rsplit('_', 1)[-1])


class RoomAccess(Filter):
    """
    owner       -- the user owns the room
    member      -- the user is a member of the room (owner included unless
                   allow_owner=False)
    participant -- the user took part in the room's draw

    room_from_state -- for callbacks, take the room number from the FSM data
                       instead of the callback data
    """

    def __init__(self, role: Role, allow_owner: bool = True, room_from_state: bool = False):
        self.role = role
        self.allow_owner = allow_owner
        self.room_from_state = room_from_state

    async def __call__(self,
                       event: CallbackQuery | Message,
                       session: AsyncSession,
                       state: FSMContext) -> bool:
        room_number = await self._room_number(event, state)
        user_id = event.from_user.id if event.from_user else None
        if room_number is None or user_id is None:
            return False

        allowed = await self._check(session, user_id, room_number)
        if not allowed:
            logger.warning(
                f'Access denied: user [{user_id}] is not {self.role} '
                f'of the room [{room_number}]'
            )
        return allowed

    async def _room_number(self, event: CallbackQuery | Message, state: FSMContext) -> int | None:
        if isinstance(event, CallbackQuery) and not self.room_from_state:
            return parse_room_number(event.data)
        value = (await state.get_data()).get('room_number')
        return parse_room_number_text(str(value)) if value is not None else None

    async def _check(self, session: AsyncSession, user_id: int, room_number: int) -> bool:
        rooms = RoomRepo(session)
        if self.role == 'owner':
            return await rooms.is_owner(user_id=user_id, room_number=room_number)

        if self.role == 'member':
            if not await rooms.is_member(user_id=user_id, room_number=room_number):
                return False
            if not self.allow_owner:
                return not await rooms.is_owner(user_id=user_id, room_number=room_number)
            return True

        if self.role == 'participant':
            recipient = await GameResultRepo(session).get_recipient(room_number=room_number, user_id=user_id)
            return recipient is not None

        raise ValueError(f'Unknown role: {self.role}')
