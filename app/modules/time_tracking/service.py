import calendar
import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from fastapi import status

from app.core.exceptions import AppException
from app.core.timezone import org_local_date
from app.dependencies.tenant import TenantContext
from app.modules.attendance.repository import AttendanceRepository
from app.modules.attendance.service import AttendanceService
from app.modules.time_tracking.repository import TimeTrackingRepository
from app.modules.time_tracking.schemas import (
    DailyWorkBreakdown,
    LiveTimerResponse,
    TimeSummaryResponse,
)


def compute_period_bounds(
    period: Literal["daily", "weekly", "monthly"], ref_date: date
) -> tuple[date, date]:
    if period == "daily":
        return ref_date, ref_date
    if period == "weekly":
        start = ref_date - timedelta(days=ref_date.weekday())
        return start, start + timedelta(days=6)
    last_day = calendar.monthrange(ref_date.year, ref_date.month)[1]
    return date(ref_date.year, ref_date.month, 1), date(ref_date.year, ref_date.month, last_day)


class TimeTrackingService:
    """Server-side working-hour, break, billable, and overtime calculation engine."""

    def __init__(
        self,
        repo: TimeTrackingRepository,
        attendance_repo: AttendanceRepository,
    ) -> None:
        self.repo = repo
        self.attendance_repo = attendance_repo
        self.attendance_service = AttendanceService(attendance_repo)

    async def get_live_timer(self, tenant: TenantContext) -> LiveTimerResponse:
        today_data = await self.attendance_service.get_today(tenant)
        now = datetime.now(UTC)
        return LiveTimerResponse(
            is_clocked_in=today_data.is_clocked_in,
            is_on_break=today_data.is_on_break,
            clock_in_at=(
                today_data.active_session.clock_in_at if today_data.active_session else None
            ),
            break_start_at=(
                today_data.active_break.break_start_at if today_data.active_break else None
            ),
            elapsed_work_seconds=today_data.elapsed_work_seconds,
            elapsed_break_seconds=today_data.elapsed_break_seconds,
            server_utc_now=now,
        )

    async def get_summary(
        self,
        tenant: TenantContext,
        *,
        period: Literal["daily", "weekly", "monthly"],
        reference_date: date | None = None,
        employee_id: uuid.UUID | None = None,
    ) -> TimeSummaryResponse:
        if employee_id is None or (
            "attendance:read" not in tenant.permissions and not tenant.user.is_super_admin
        ):
            emp = await self.attendance_repo.get_employee_by_user(
                tenant.organization_id, tenant.user.id
            )
            if emp is None:
                raise AppException(
                    code="EMPLOYEE_PROFILE_NOT_FOUND",
                    message="Your user account is not linked to an employee profile.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            target_employee_id = emp.id
        else:
            target_employee_id = employee_id

        ref = reference_date or org_local_date(
            datetime.now(UTC), tenant.organization.timezone
        )
        start_date, end_date = compute_period_bounds(period, ref)
        records = await self.repo.list_records_in_range(
            tenant.organization_id, target_employee_id, start_date, end_date
        )

        by_day: dict[date, dict[str, int]] = defaultdict(
            lambda: {
                "work_minutes": 0,
                "break_minutes": 0,
                "overtime_minutes": 0,
                "billable_minutes": 0,
                "non_billable_minutes": 0,
            }
        )

        for rec in records:
            bucket = by_day[rec.work_date]
            bucket["work_minutes"] += rec.total_work_minutes
            bucket["break_minutes"] += rec.total_break_minutes
            bucket["overtime_minutes"] += rec.overtime_minutes
            bucket["billable_minutes"] += rec.billable_minutes
            bucket["non_billable_minutes"] += max(0, rec.total_work_minutes - rec.billable_minutes)

        breakdown = [
            DailyWorkBreakdown(work_date=day, **vals)
            for day, vals in sorted(by_day.items(), key=lambda x: x[0])
        ]

        return TimeSummaryResponse(
            period=period,
            start_date=start_date,
            end_date=end_date,
            employee_id=target_employee_id,
            total_work_minutes=sum(d.work_minutes for d in breakdown),
            total_break_minutes=sum(d.break_minutes for d in breakdown),
            overtime_minutes=sum(d.overtime_minutes for d in breakdown),
            billable_minutes=sum(d.billable_minutes for d in breakdown),
            non_billable_minutes=sum(d.non_billable_minutes for d in breakdown),
            days_worked=len(breakdown),
            daily_breakdown=breakdown,
        )
