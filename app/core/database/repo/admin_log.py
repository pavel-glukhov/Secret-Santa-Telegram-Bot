from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.models import AdminAction, User

LIMIT = 30


class AdminLogRepo:
    """The log of the administrators, shown in the admin panel."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def add(self, admin_id: int | None, action: str, target: object = None, details: object = None) -> None:
        """admin_id None: the bot did it itself."""
        self.session.add(AdminAction(
            admin_id=admin_id, action=action,
            target=str(target)[:256] if target is not None else None,
            details=str(details)[:256] if details is not None else None))
        await self.session.commit()

    async def list(self, limit: int = LIMIT, offset: int = 0) -> list[dict]:
        """The newest first; admin is None for the bot itself."""
        statement = (select(AdminAction, User).outerjoin(User, User.user_id == AdminAction.admin_id)
                     .order_by(AdminAction.id.desc()).limit(limit).offset(offset))
        return [{
            'action': entry.action,
            'target': entry.target,
            'details': entry.details,
            'created_at': entry.created_at.isoformat() if entry.created_at else None,
            'admin': ({'user_id': entry.admin_id, 'username': user.username if user else None,
                       'name': user.first_name if user else None} if entry.admin_id is not None else None),
        } for entry, user in (await self.session.execute(statement)).all()]
