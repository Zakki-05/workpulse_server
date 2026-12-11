import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.organizations.models import Holiday, Organization, Subscription


class OrganizationRepository:
    """Data-access layer for organizations and holiday calendars."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, org_id: uuid.UUID) -> Organization | None:
        stmt = select(Organization).where(
            Organization.id == org_id,
            Organization.deleted_at.is_(None),
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_all(self, *, offset: int = 0, limit: int = 20) -> tuple[list[Organization], int]:
        base = select(Organization).where(Organization.deleted_at.is_(None))
        total = (
            await self.session.execute(select(func.count()).select_from(base.subquery()))
        ).scalar_one()
        items = list(
            (
                await self.session.execute(
                    base.order_by(Organization.created_at.desc()).offset(offset).limit(limit)
                )
            )
            .scalars()
            .all()
        )
        return items, total

    async def list_holidays(
        self, org_id: uuid.UUID, *, year: int | None = None
    ) -> list[Holiday]:
        stmt = select(Holiday).where(Holiday.organization_id == org_id)
        if year is not None:
            stmt = stmt.where(func.extract("year", Holiday.holiday_date) == year)
        stmt = stmt.order_by(Holiday.holiday_date.asc())
        return list((await self.session.execute(stmt)).scalars().all())

    async def create_holiday(self, holiday: Holiday) -> Holiday:
        self.session.add(holiday)
        await self.session.flush()
        return holiday

    async def get_holiday(self, org_id: uuid.UUID, holiday_id: uuid.UUID) -> Holiday | None:
        stmt = select(Holiday).where(
            Holiday.id == holiday_id,
            Holiday.organization_id == org_id,
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def delete_holiday(self, holiday: Holiday) -> None:
        await self.session.delete(holiday)
        await self.session.flush()

    async def get_subscription(self, org_id: uuid.UUID) -> Subscription | None:
        stmt = select(Subscription).where(Subscription.organization_id == org_id)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def create_subscription(self, sub: Subscription) -> Subscription:
        self.session.add(sub)
        await self.session.flush()
        return sub
