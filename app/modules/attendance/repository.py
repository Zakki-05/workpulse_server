import uuid
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.modules.attendance.models import AttendanceEvent, AttendanceRecord, BreakRecord
from app.modules.employees.models import Employee, OfficeLocation


class AttendanceRepository:
    """Tenant-scoped data-access layer for attendance, breaks, and events."""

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

    async def list_active_office_locations(self, org_id: uuid.UUID) -> list[OfficeLocation]:
        stmt = select(OfficeLocation).where(
            OfficeLocation.organization_id == org_id,
            OfficeLocation.is_active.is_(True),
            OfficeLocation.deleted_at.is_(None),
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def get_active_session(
        self, org_id: uuid.UUID, employee_id: uuid.UUID
    ) -> AttendanceRecord | None:
        stmt = (
            select(AttendanceRecord)
            .options(selectinload(AttendanceRecord.breaks))
            .where(
                AttendanceRecord.organization_id == org_id,
                AttendanceRecord.employee_id == employee_id,
                AttendanceRecord.clock_out_at.is_(None),
                AttendanceRecord.deleted_at.is_(None),
            )
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_active_break(
        self, org_id: uuid.UUID, attendance_record_id: uuid.UUID
    ) -> BreakRecord | None:
        stmt = select(BreakRecord).where(
            BreakRecord.organization_id == org_id,
            BreakRecord.attendance_record_id == attendance_record_id,
            BreakRecord.break_end_at.is_(None),
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_latest_location_event(
        self, org_id: uuid.UUID, employee_id: uuid.UUID
    ) -> AttendanceEvent | None:
        stmt = (
            select(AttendanceEvent)
            .where(
                AttendanceEvent.organization_id == org_id,
                AttendanceEvent.employee_id == employee_id,
                AttendanceEvent.latitude.is_not(None),
                AttendanceEvent.longitude.is_not(None),
            )
            .order_by(AttendanceEvent.occurred_at.desc())
            .limit(1)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_record_by_id(
        self, org_id: uuid.UUID, record_id: uuid.UUID
    ) -> AttendanceRecord | None:
        stmt = (
            select(AttendanceRecord)
            .options(selectinload(AttendanceRecord.breaks))
            .where(
                AttendanceRecord.id == record_id,
                AttendanceRecord.organization_id == org_id,
                AttendanceRecord.deleted_at.is_(None),
            )
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_records_for_date(
        self, org_id: uuid.UUID, employee_id: uuid.UUID, work_date: date
    ) -> list[AttendanceRecord]:
        stmt = (
            select(AttendanceRecord)
            .options(selectinload(AttendanceRecord.breaks))
            .where(
                AttendanceRecord.organization_id == org_id,
                AttendanceRecord.employee_id == employee_id,
                AttendanceRecord.work_date == work_date,
                AttendanceRecord.deleted_at.is_(None),
            )
            .order_by(AttendanceRecord.clock_in_at.asc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def list_history(
        self,
        org_id: uuid.UUID,
        *,
        employee_id: uuid.UUID | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        status: str | None = None,
        offset: int = 0,
        limit: int = 20,
    ) -> tuple[list[AttendanceRecord], int]:
        base = select(AttendanceRecord).where(
            AttendanceRecord.organization_id == org_id,
            AttendanceRecord.deleted_at.is_(None),
        )
        if employee_id is not None:
            base = base.where(AttendanceRecord.employee_id == employee_id)
        if start_date is not None:
            base = base.where(AttendanceRecord.work_date >= start_date)
        if end_date is not None:
            base = base.where(AttendanceRecord.work_date <= end_date)
        if status is not None:
            base = base.where(AttendanceRecord.status == status)

        total = (
            await self.session.execute(select(func.count()).select_from(base.subquery()))
        ).scalar_one()
        items = list(
            (
                await self.session.execute(
                    base.options(selectinload(AttendanceRecord.breaks))
                    .order_by(
                        AttendanceRecord.work_date.desc(),
                        AttendanceRecord.clock_in_at.desc(),
                    )
                    .offset(offset)
                    .limit(limit)
                )
            )
            .scalars()
            .all()
        )
        return items, total

    async def create_record(self, record: AttendanceRecord) -> AttendanceRecord:
        self.session.add(record)
        await self.session.flush()
        return record

    async def create_break(self, break_record: BreakRecord) -> BreakRecord:
        self.session.add(break_record)
        await self.session.flush()
        return break_record

    async def create_event(self, event: AttendanceEvent) -> AttendanceEvent:
        self.session.add(event)
        await self.session.flush()
        return event
