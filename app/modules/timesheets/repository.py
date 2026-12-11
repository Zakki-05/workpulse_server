import uuid
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.modules.attendance.models import AttendanceRecord
from app.modules.employees.models import Employee
from app.modules.timesheets.models import Timesheet


class TimesheetRepository:
    """Tenant-scoped data-access layer for timesheets and entries."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_employee_by_user(self, org_id: uuid.UUID, user_id: uuid.UUID) -> Employee | None:
        stmt = select(Employee).where(
            Employee.organization_id == org_id,
            Employee.user_id == user_id,
            Employee.deleted_at.is_(None),
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_completed_attendance_in_range(
        self,
        org_id: uuid.UUID,
        employee_id: uuid.UUID,
        start_date: date,
        end_date: date,
    ) -> list[AttendanceRecord]:
        stmt = (
            select(AttendanceRecord)
            .where(
                AttendanceRecord.organization_id == org_id,
                AttendanceRecord.employee_id == employee_id,
                AttendanceRecord.work_date >= start_date,
                AttendanceRecord.work_date <= end_date,
                AttendanceRecord.clock_out_at.is_not(None),
                AttendanceRecord.deleted_at.is_(None),
            )
            .order_by(AttendanceRecord.work_date.asc(), AttendanceRecord.clock_in_at.asc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def get_by_period(
        self,
        org_id: uuid.UUID,
        employee_id: uuid.UUID,
        period_type: str,
        start_date: date,
        end_date: date,
    ) -> Timesheet | None:
        stmt = (
            select(Timesheet)
            .options(selectinload(Timesheet.entries))
            .where(
                Timesheet.organization_id == org_id,
                Timesheet.employee_id == employee_id,
                Timesheet.period_type == period_type,
                Timesheet.start_date == start_date,
                Timesheet.end_date == end_date,
                Timesheet.deleted_at.is_(None),
            )
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_by_id(self, org_id: uuid.UUID, timesheet_id: uuid.UUID) -> Timesheet | None:
        stmt = (
            select(Timesheet)
            .options(selectinload(Timesheet.entries))
            .where(
                Timesheet.id == timesheet_id,
                Timesheet.organization_id == org_id,
                Timesheet.deleted_at.is_(None),
            )
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_timesheets(
        self,
        org_id: uuid.UUID,
        *,
        employee_id: uuid.UUID | None = None,
        status: str | None = None,
        offset: int = 0,
        limit: int = 20,
    ) -> tuple[list[Timesheet], int]:
        base = select(Timesheet).where(
            Timesheet.organization_id == org_id,
            Timesheet.deleted_at.is_(None),
        )
        if employee_id is not None:
            base = base.where(Timesheet.employee_id == employee_id)
        if status is not None:
            base = base.where(Timesheet.status == status)

        total = (
            await self.session.execute(select(func.count()).select_from(base.subquery()))
        ).scalar_one()
        items = list(
            (
                await self.session.execute(
                    base.options(selectinload(Timesheet.entries))
                    .order_by(Timesheet.start_date.desc())
                    .offset(offset)
                    .limit(limit)
                )
            )
            .scalars()
            .all()
        )
        return items, total

    async def create_timesheet(self, ts: Timesheet) -> Timesheet:
        self.session.add(ts)
        await self.session.flush()
        return ts
