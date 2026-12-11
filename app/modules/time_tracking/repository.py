import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance.models import AttendanceRecord


class TimeTrackingRepository:
    """Read-only aggregation queries over verified attendance records."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_records_in_range(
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
                AttendanceRecord.deleted_at.is_(None),
            )
            .order_by(AttendanceRecord.work_date.asc(), AttendanceRecord.clock_in_at.asc())
        )
        return list((await self.session.execute(stmt)).scalars().all())
