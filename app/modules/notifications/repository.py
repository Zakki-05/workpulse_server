import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.notifications.models import Notification, NotificationPreference


class NotificationRepository:
    """Tenant-scoped data-access layer for notifications and preferences."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_for_user(
        self,
        org_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        unread_only: bool = False,
        offset: int = 0,
        limit: int = 20,
    ) -> tuple[list[Notification], int]:
        base = select(Notification).where(
            Notification.organization_id == org_id,
            Notification.user_id == user_id,
        )
        if unread_only:
            base = base.where(Notification.is_read.is_(False))

        total = (
            await self.session.execute(select(func.count()).select_from(base.subquery()))
        ).scalar_one()
        items = list(
            (
                await self.session.execute(
                    base.order_by(Notification.created_at.desc()).offset(offset).limit(limit)
                )
            )
            .scalars()
            .all()
        )
        return items, total

    async def get_by_id(
        self, org_id: uuid.UUID, user_id: uuid.UUID, notification_id: uuid.UUID
    ) -> Notification | None:
        stmt = select(Notification).where(
            Notification.id == notification_id,
            Notification.organization_id == org_id,
            Notification.user_id == user_id,
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def mark_all_read(self, org_id: uuid.UUID, user_id: uuid.UUID) -> int:
        now = datetime.now(UTC)
        stmt = (
            update(Notification)
            .where(
                Notification.organization_id == org_id,
                Notification.user_id == user_id,
                Notification.is_read.is_(False),
            )
            .values(is_read=True, read_at=now)
        )
        res = await self.session.execute(stmt)
        return res.rowcount or 0

    async def create_notification(self, notif: Notification) -> Notification:
        self.session.add(notif)
        await self.session.flush()
        return notif

    async def get_preferences(
        self, org_id: uuid.UUID, user_id: uuid.UUID
    ) -> NotificationPreference | None:
        stmt = select(NotificationPreference).where(
            NotificationPreference.organization_id == org_id,
            NotificationPreference.user_id == user_id,
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def create_preferences(self, pref: NotificationPreference) -> NotificationPreference:
        self.session.add(pref)
        await self.session.flush()
        return pref
