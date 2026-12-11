import uuid
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance.models import AttendanceRecord
from app.modules.employees.models import Department, Employee
from app.modules.leaves.models import LeaveRequest
from app.modules.timesheets.models import Timesheet


class ReportsRepository:
    """Tenant-scoped analytical queries across employees, attendance, leaves, and timesheets."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def count_active_employees(self, org_id: uuid.UUID) -> int:
        stmt = select(func.count(Employee.id)).where(
            Employee.organization_id == org_id,
            Employee.employment_status == "active",
            Employee.deleted_at.is_(None),
        )
        return (await self.session.execute(stmt)).scalar_one()

    async def count_currently_working(self, org_id: uuid.UUID) -> int:
        stmt = select(func.count(AttendanceRecord.id)).where(
            AttendanceRecord.organization_id == org_id,
            AttendanceRecord.clock_out_at.is_(None),
            AttendanceRecord.deleted_at.is_(None),
        )
        return (await self.session.execute(stmt)).scalar_one()

    async def count_pending_leaves(self, org_id: uuid.UUID) -> int:
        stmt = select(func.count(LeaveRequest.id)).where(
            LeaveRequest.organization_id == org_id,
            LeaveRequest.status == "pending",
            LeaveRequest.deleted_at.is_(None),
        )
        return (await self.session.execute(stmt)).scalar_one()

    async def count_pending_timesheets(self, org_id: uuid.UUID) -> int:
        stmt = select(func.count(Timesheet.id)).where(
            Timesheet.organization_id == org_id,
            Timesheet.status == "submitted",
            Timesheet.deleted_at.is_(None),
        )
        return (await self.session.execute(stmt)).scalar_one()

    async def get_attendance_with_employees(
        self,
        org_id: uuid.UUID,
        *,
        start_date: date,
        end_date: date,
        department_id: uuid.UUID | None = None,
        employee_id: uuid.UUID | None = None,
    ) -> list[tuple[AttendanceRecord, Employee, Department | None]]:
        stmt = (
            select(AttendanceRecord, Employee, Department)
            .join(Employee, Employee.id == AttendanceRecord.employee_id)
            .outerjoin(Department, Department.id == Employee.department_id)
            .where(
                AttendanceRecord.organization_id == org_id,
                AttendanceRecord.work_date >= start_date,
                AttendanceRecord.work_date <= end_date,
                AttendanceRecord.deleted_at.is_(None),
                Employee.deleted_at.is_(None),
            )
            .order_by(AttendanceRecord.work_date.desc(), Employee.full_name.asc())
        )
        if department_id is not None:
            stmt = stmt.where(Employee.department_id == department_id)
        if employee_id is not None:
            stmt = stmt.where(Employee.id == employee_id)
        return list((await self.session.execute(stmt)).all())

    async def list_employees_with_departments(
        self, org_id: uuid.UUID
    ) -> list[tuple[Employee, Department | None]]:
        stmt = (
            select(Employee, Department)
            .outerjoin(Department, Department.id == Employee.department_id)
            .where(
                Employee.organization_id == org_id,
                Employee.employment_status == "active",
                Employee.deleted_at.is_(None),
            )
        )
        return list((await self.session.execute(stmt)).all())
