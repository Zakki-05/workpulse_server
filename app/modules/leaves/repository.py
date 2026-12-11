import uuid
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.modules.employees.models import Employee
from app.modules.leaves.models import LeaveBalance, LeaveRequest, LeaveType
from app.modules.organizations.models import Holiday


class LeaveRepository:
    """Tenant-scoped data-access layer for leave types, balances, and requests."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_employee_by_user(self, org_id: uuid.UUID, user_id: uuid.UUID) -> Employee | None:
        stmt = select(Employee).where(
            Employee.organization_id == org_id,
            Employee.user_id == user_id,
            Employee.deleted_at.is_(None),
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_employee_by_id(
        self, org_id: uuid.UUID, employee_id: uuid.UUID
    ) -> Employee | None:
        stmt = select(Employee).where(
            Employee.id == employee_id,
            Employee.organization_id == org_id,
            Employee.deleted_at.is_(None),
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_leave_types(self, org_id: uuid.UUID) -> list[LeaveType]:
        stmt = (
            select(LeaveType)
            .where(LeaveType.organization_id == org_id, LeaveType.deleted_at.is_(None))
            .order_by(LeaveType.name.asc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def get_leave_type(
        self, org_id: uuid.UUID, leave_type_id: uuid.UUID
    ) -> LeaveType | None:
        stmt = select(LeaveType).where(
            LeaveType.id == leave_type_id,
            LeaveType.organization_id == org_id,
            LeaveType.deleted_at.is_(None),
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def create_leave_type(self, lt: LeaveType) -> LeaveType:
        self.session.add(lt)
        await self.session.flush()
        return lt

    async def list_holiday_dates(
        self, org_id: uuid.UUID, start_date: date, end_date: date
    ) -> set[date]:
        stmt = select(Holiday.holiday_date).where(
            Holiday.organization_id == org_id,
            Holiday.holiday_date >= start_date,
            Holiday.holiday_date <= end_date,
        )
        return set((await self.session.execute(stmt)).scalars().all())

    async def get_balance(
        self,
        org_id: uuid.UUID,
        employee_id: uuid.UUID,
        leave_type_id: uuid.UUID,
        year: int,
    ) -> LeaveBalance | None:
        stmt = select(LeaveBalance).where(
            LeaveBalance.organization_id == org_id,
            LeaveBalance.employee_id == employee_id,
            LeaveBalance.leave_type_id == leave_type_id,
            LeaveBalance.year == year,
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_balances(
        self, org_id: uuid.UUID, employee_id: uuid.UUID, year: int
    ) -> list[LeaveBalance]:
        stmt = (
            select(LeaveBalance)
            .options(selectinload(LeaveBalance.leave_type))
            .where(
                LeaveBalance.organization_id == org_id,
                LeaveBalance.employee_id == employee_id,
                LeaveBalance.year == year,
            )
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def create_balance(self, balance: LeaveBalance) -> LeaveBalance:
        self.session.add(balance)
        await self.session.flush()
        return balance

    async def find_overlapping_leave(
        self,
        org_id: uuid.UUID,
        employee_id: uuid.UUID,
        start_date: date,
        end_date: date,
    ) -> LeaveRequest | None:
        stmt = select(LeaveRequest).where(
            LeaveRequest.organization_id == org_id,
            LeaveRequest.employee_id == employee_id,
            LeaveRequest.deleted_at.is_(None),
            LeaveRequest.status.in_(["pending", "approved"]),
            LeaveRequest.start_date <= end_date,
            LeaveRequest.end_date >= start_date,
        )
        return (await self.session.execute(stmt)).scalars().first()

    async def create_leave_request(self, req: LeaveRequest) -> LeaveRequest:
        self.session.add(req)
        await self.session.flush()
        return req

    async def get_leave_request(
        self, org_id: uuid.UUID, leave_id: uuid.UUID
    ) -> LeaveRequest | None:
        stmt = (
            select(LeaveRequest)
            .options(selectinload(LeaveRequest.leave_type))
            .where(
                LeaveRequest.id == leave_id,
                LeaveRequest.organization_id == org_id,
                LeaveRequest.deleted_at.is_(None),
            )
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_leave_requests(
        self,
        org_id: uuid.UUID,
        *,
        employee_id: uuid.UUID | None = None,
        status: str | None = None,
        offset: int = 0,
        limit: int = 20,
    ) -> tuple[list[LeaveRequest], int]:
        base = select(LeaveRequest).where(
            LeaveRequest.organization_id == org_id,
            LeaveRequest.deleted_at.is_(None),
        )
        if employee_id is not None:
            base = base.where(LeaveRequest.employee_id == employee_id)
        if status is not None:
            base = base.where(LeaveRequest.status == status)

        total = (
            await self.session.execute(select(func.count()).select_from(base.subquery()))
        ).scalar_one()
        items = list(
            (
                await self.session.execute(
                    base.order_by(LeaveRequest.created_at.desc()).offset(offset).limit(limit)
                )
            )
            .scalars()
            .all()
        )
        return items, total
