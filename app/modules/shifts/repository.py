import uuid
from datetime import date

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.modules.employees.models import Employee
from app.modules.shifts.models import Shift, ShiftAssignment, ShiftChangeRequest


class ShiftRepository:
    """Tenant-scoped data-access layer for shifts, assignments, and change requests."""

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

    async def list_shifts(self, org_id: uuid.UUID) -> list[Shift]:
        stmt = (
            select(Shift)
            .where(Shift.organization_id == org_id, Shift.deleted_at.is_(None))
            .order_by(Shift.name.asc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def get_shift(self, org_id: uuid.UUID, shift_id: uuid.UUID) -> Shift | None:
        stmt = select(Shift).where(
            Shift.id == shift_id,
            Shift.organization_id == org_id,
            Shift.deleted_at.is_(None),
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def create_shift(self, shift: Shift) -> Shift:
        self.session.add(shift)
        await self.session.flush()
        return shift

    async def find_overlapping_assignment(
        self,
        org_id: uuid.UUID,
        employee_id: uuid.UUID,
        effective_from: date,
        effective_to: date | None,
    ) -> ShiftAssignment | None:
        stmt = select(ShiftAssignment).where(
            ShiftAssignment.organization_id == org_id,
            ShiftAssignment.employee_id == employee_id,
            ShiftAssignment.status == "active",
            or_(
                ShiftAssignment.effective_to.is_(None),
                ShiftAssignment.effective_to >= effective_from,
            ),
        )
        if effective_to is not None:
            stmt = stmt.where(ShiftAssignment.effective_from <= effective_to)
        return (await self.session.execute(stmt)).scalars().first()

    async def create_assignment(self, assignment: ShiftAssignment) -> ShiftAssignment:
        self.session.add(assignment)
        await self.session.flush()
        return assignment

    async def list_assignments_in_range(
        self,
        org_id: uuid.UUID,
        start_date: date,
        end_date: date,
        *,
        employee_id: uuid.UUID | None = None,
    ) -> list[ShiftAssignment]:
        stmt = (
            select(ShiftAssignment)
            .options(selectinload(ShiftAssignment.shift))
            .where(
                ShiftAssignment.organization_id == org_id,
                ShiftAssignment.status == "active",
                ShiftAssignment.effective_from <= end_date,
                or_(
                    ShiftAssignment.effective_to.is_(None),
                    ShiftAssignment.effective_to >= start_date,
                ),
            )
        )
        if employee_id is not None:
            stmt = stmt.where(ShiftAssignment.employee_id == employee_id)
        return list((await self.session.execute(stmt)).scalars().all())

    async def list_change_requests(
        self,
        org_id: uuid.UUID,
        *,
        employee_id: uuid.UUID | None = None,
        status: str | None = None,
    ) -> list[ShiftChangeRequest]:
        stmt = select(ShiftChangeRequest).where(
            ShiftChangeRequest.organization_id == org_id
        )
        if employee_id is not None:
            stmt = stmt.where(ShiftChangeRequest.employee_id == employee_id)
        if status is not None:
            stmt = stmt.where(ShiftChangeRequest.status == status)
        stmt = stmt.order_by(ShiftChangeRequest.created_at.desc())
        return list((await self.session.execute(stmt)).scalars().all())

    async def get_change_request(
        self, org_id: uuid.UUID, request_id: uuid.UUID
    ) -> ShiftChangeRequest | None:
        stmt = select(ShiftChangeRequest).where(
            and_(
                ShiftChangeRequest.id == request_id,
                ShiftChangeRequest.organization_id == org_id,
            )
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def create_change_request(self, req: ShiftChangeRequest) -> ShiftChangeRequest:
        self.session.add(req)
        await self.session.flush()
        return req
