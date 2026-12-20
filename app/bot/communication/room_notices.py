"""Messages the owner of a room gets about its members."""
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.communication.telegram_messaging import safe_send_message
from app.bot.formatting import format_html
from app.bot.handlers.formatters import get_full_name
from app.bot.keyboards.common import generate_inline_keyboard
from app.bot.languages.loader import language_return_dataclass
from app.core.database.models import Room, User
from app.core.database.repo.rooms import RoomRepo
from app.core.redis import get_redis_client


async def tell_owner_about_member(session: AsyncSession, room: Room, member: User | None, joined: bool) -> None:
    """The owner learns that member joined (joined=True) or left the room."""
    if member is None or room.owner_id is None or room.owner_id == member.user_id:
        return
    owner = await session.get(User, room.owner_id)
    if owner is None:
        return

    lang = await language_return_dataclass(get_redis_client(), owner.language)
    texts = lang.messages.rooms_menu.members
    await safe_send_message(
        user_id=owner.user_id,
        text=format_html(texts.joined_notice if joined else texts.left_notice,
                         room_name=room.name,
                         name=get_full_name(member) or lang.formatter.name_is_not_specified,
                         count=await RoomRepo(session).count_members(room.number)),
        reply_markup=generate_inline_keyboard({lang.buttons.room_menu.subscribe.to_room: f'room_menu_{room.number}'}),
    )
