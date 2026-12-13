import uuid
from datetime import UTC, date, datetime

from fastapi import status

from app.core.exceptions import AppException
from app.core.pagination import PaginatedResponse, PaginationParams
from app.core.timezone import org_local_date, org_local_datetime
from app.dependencies.tenant import TenantContext
from app.integrations.geofencing.service import (
    find_nearest_geofence,
    is_suspicious_location_jump,
)
from app.modules.attendance.models import AttendanceEvent, AttendanceRecord, BreakRecord
from app.modules.attendance.repository import AttendanceRepository
from app.modules.attendance.schemas import (
    AttendanceCorrectionRequest,
    AttendanceRecordResponse,
    BreakEndRequest,
    BreakRecordResponse,
    BreakStartRequest,
    ClockInRequest,
    ClockOutRequest,
    TodayAttendanceResponse,
)
from app.modules.employees.models import Employee
from app.modules.organizations.models import Organization


def recalculate_session_metrics(record: AttendanceRecord, org: Organization) -> None:
    """Compute work, break, overtime, billable, late, and early-departure metrics in UTC."""
    settings = org.settings or {}
    work_start_str = settings.get("work_start_time", "09:00")
    work_end_str = settings.get("work_end_time", "18:00")
    grace_minutes = int(settings.get("grace_period_minutes", 15))
    half_day_hours = float(settings.get("half_day_hours", 4.0))
    break_cfg = settings.get("break_policy", {})
    paid_breaks = bool(break_cfg.get("paid_breaks", False))
    overtime_cfg = settings.get("overtime_policy", {})
    overtime_enabled = bool(overtime_cfg.get("enabled", True))
    overtime_threshold_minutes = int(float(overtime_cfg.get("daily_threshold_hours", 8.0)) * 60)

    # Late check
    expected_start = org_local_datetime(record.work_date, work_start_str, org.timezone)
    late_delta = int((record.clock_in_at - expected_start).total_seconds() // 60)
    if late_delta > grace_minutes:
        record.is_late = True
        record.late_minutes = late_delta
    else:
        record.is_late = False
        record.late_minutes = 0

    completed_breaks = [b for b in record.breaks if b.break_end_at is not None]
    total_break_minutes = sum(b.duration_minutes for b in completed_breaks)
    record.total_break_minutes = total_break_minutes

    if record.clock_out_at is None:
        record.status = "late" if record.is_late else "present"
        return

    gross_minutes = max(0, int((record.clock_out_at - record.clock_in_at).total_seconds() // 60))
    work_minutes = gross_minutes if paid_breaks else max(0, gross_minutes - total_break_minutes)
    record.total_work_minutes = work_minutes
    record.billable_minutes = work_minutes if record.is_billable else 0

    if overtime_enabled:
        record.overtime_minutes = max(0, work_minutes - overtime_threshold_minutes)
    else:
        record.overtime_minutes = 0

    # Early departure check
    expected_end = org_local_datetime(record.work_date, work_end_str, org.timezone)
    if expected_end <= expected_start:
        # Overnight policy window
        from datetime import timedelta

        expected_end = expected_end + timedelta(days=1)
    early_delta = int((expected_end - record.clock_out_at).total_seconds() // 60)
    if early_delta > 0:
        record.is_early_departure = True
        record.early_departure_minutes = early_delta
    else:
        record.is_early_departure = False
        record.early_departure_minutes = 0

    if work_minutes < int(half_day_hours * 60):
        record.status = "half_day"
    elif record.is_late:
        record.status = "late"
    else:
        record.status = "present"


class AttendanceService:
    """Business logic for clock-in/out, breaks, geofencing, and corrections."""

    def __init__(self, repo: AttendanceRepository) -> None:
        self.repo = repo

    async def _require_current_employee(self, tenant: TenantContext) -> Employee:
        emp = await self.repo.get_employee_by_user(tenant.organization_id, tenant.user.id)
        if emp is None:
            raise AppException(
                code="EMPLOYEE_PROFILE_NOT_FOUND",
                message="Your user account is not linked to an employee profile.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        return emp

    async def _evaluate_location(
        self,
        org: Organization,
        employee_id: uuid.UUID,
        *,
        latitude: float | None,
        longitude: float | None,
        now: datetime,
    ) -> tuple[bool, bool, uuid.UUID | None, float | None]:
        geofence_required = bool((org.settings or {}).get("geofence_required", False))
        if latitude is None or longitude is None:
            if geofence_required:
                raise AppException(
                    code="LOCATION_REQUIRED",
                    message="GPS coordinates are required by organization attendance policy.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            return False, False, None, None

        locations = await self.repo.list_active_office_locations(org.id)
        match = find_nearest_geofence(latitude, longitude, locations)
        geofence_verified = match.within_geofence if match else False
        if geofence_required and not geofence_verified:
            raise AppException(
                code="OUTSIDE_GEOFENCE",
                message="You are outside the approved office geofence radius.",
                status_code=status.HTTP_403_FORBIDDEN,
                details={
                    "nearest_location": match.location_name if match else None,
                    "distance_meters": match.distance_meters if match else None,
                },
            )

        suspicious = False
        prev_event = await self.repo.get_latest_location_event(org.id, employee_id)
        if prev_event and prev_event.latitude is not None and prev_event.longitude is not None:
            suspicious = is_suspicious_location_jump(
                prev_event.latitude,
                prev_event.longitude,
                prev_event.occurred_at,
                latitude,
                longitude,
                now,
            )

        return (
            geofence_verified,
            suspicious,
            match.location_id if match else None,
            match.distance_meters if match else None,
        )

    async def clock_in(
        self, tenant: TenantContext, payload: ClockInRequest
    ) -> AttendanceRecordResponse:
        emp = await self._require_current_employee(tenant)
        active = await self.repo.get_active_session(tenant.organization_id, emp.id)
        if active is not None:
            raise AppException(
                code="ALREADY_CLOCKED_IN",
                message="You already have an active clock-in session.",
                status_code=status.HTTP_409_CONFLICT,
            )

        now = datetime.now(UTC)
        geofence_ok, suspicious, loc_id, dist_m = await self._evaluate_location(
            tenant.organization,
            emp.id,
            latitude=payload.latitude,
            longitude=payload.longitude,
            now=now,
        )

        work_date = org_local_date(now, tenant.organization.timezone)
        record = AttendanceRecord(
            organization_id=tenant.organization_id,
            employee_id=emp.id,
            work_date=work_date,
            clock_in_at=now,
            is_billable=payload.is_billable,
            is_geofence_verified=geofence_ok,
            suspicious_flag=suspicious,
            notes=payload.notes,
            breaks=[],
        )
        recalculate_session_metrics(record, tenant.organization)
        await self.repo.create_record(record)

        await self.repo.create_event(
            AttendanceEvent(
                organization_id=tenant.organization_id,
                attendance_record_id=record.id,
                employee_id=emp.id,
                event_type="clock_in",
                occurred_at=now,
                latitude=payload.latitude,
                longitude=payload.longitude,
                accuracy_meters=payload.accuracy_meters,
                office_location_id=loc_id,
                distance_meters=dist_m,
                actor_user_id=tenant.user.id,
            )
        )
        await self.repo.session.commit()
        refreshed = await self.repo.get_record_by_id(tenant.organization_id, record.id)
        return AttendanceRecordResponse.model_validate(refreshed or record)

    async def clock_out(
        self, tenant: TenantContext, payload: ClockOutRequest
    ) -> AttendanceRecordResponse:
        emp = await self._require_current_employee(tenant)
        record = await self.repo.get_active_session(tenant.organization_id, emp.id)
        if record is None:
            raise AppException(
                code="NOT_CLOCKED_IN",
                message="No active clock-in session found.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        now = datetime.now(UTC)
        geofence_ok, suspicious, loc_id, dist_m = await self._evaluate_location(
            tenant.organization,
            emp.id,
            latitude=payload.latitude,
            longitude=payload.longitude,
            now=now,
        )

        # Auto-close any open break cleanly on clock-out
        active_break = await self.repo.get_active_break(tenant.organization_id, record.id)
        if active_break is not None:
            active_break.break_end_at = now
            active_break.duration_minutes = max(
                0, int((now - active_break.break_start_at).total_seconds() // 60)
            )
            await self.repo.create_event(
                AttendanceEvent(
                    organization_id=tenant.organization_id,
                    attendance_record_id=record.id,
                    employee_id=emp.id,
                    event_type="break_end",
                    occurred_at=now,
                    actor_user_id=tenant.user.id,
                    reason="Auto-ended on clock-out",
                )
            )

        record.clock_out_at = now
        if payload.notes:
            record.notes = payload.notes
        if suspicious:
            record.suspicious_flag = True
        if geofence_ok and not record.is_geofence_verified:
            record.is_geofence_verified = True

        recalculate_session_metrics(record, tenant.organization)

        await self.repo.create_event(
            AttendanceEvent(
                organization_id=tenant.organization_id,
                attendance_record_id=record.id,
                employee_id=emp.id,
                event_type="clock_out",
                occurred_at=now,
                latitude=payload.latitude,
                longitude=payload.longitude,
                accuracy_meters=payload.accuracy_meters,
                office_location_id=loc_id,
                distance_meters=dist_m,
                actor_user_id=tenant.user.id,
            )
        )
        await self.repo.session.commit()
        refreshed = await self.repo.get_record_by_id(tenant.organization_id, record.id)
        return AttendanceRecordResponse.model_validate(refreshed or record)

    async def start_break(
        self, tenant: TenantContext, payload: BreakStartRequest
    ) -> BreakRecordResponse:
        emp = await self._require_current_employee(tenant)
        record = await self.repo.get_active_session(tenant.organization_id, emp.id)
        if record is None:
            raise AppException(
                code="NOT_CLOCKED_IN",
                message="You must be clocked in to start a break.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        existing_break = await self.repo.get_active_break(tenant.organization_id, record.id)
        if existing_break is not None:
            raise AppException(
                code="ALREADY_ON_BREAK",
                message="You already have an active break.",
                status_code=status.HTTP_409_CONFLICT,
            )

        now = datetime.now(UTC)
        brk = BreakRecord(
            organization_id=tenant.organization_id,
            attendance_record_id=record.id,
            employee_id=emp.id,
            break_start_at=now,
            break_type=payload.break_type,
            notes=payload.notes,
        )
        await self.repo.create_break(brk)
        await self.repo.create_event(
            AttendanceEvent(
                organization_id=tenant.organization_id,
                attendance_record_id=record.id,
                employee_id=emp.id,
                event_type="break_start",
                occurred_at=now,
                actor_user_id=tenant.user.id,
                payload={"break_type": payload.break_type},
            )
        )
        await self.repo.session.commit()
        await self.repo.session.refresh(brk)
        return BreakRecordResponse.model_validate(brk)

    async def end_break(
        self, tenant: TenantContext, payload: BreakEndRequest
    ) -> BreakRecordResponse:
        emp = await self._require_current_employee(tenant)
        record = await self.repo.get_active_session(tenant.organization_id, emp.id)
        if record is None:
            raise AppException(
                code="NOT_CLOCKED_IN",
                message="No active clock-in session found.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        brk = await self.repo.get_active_break(tenant.organization_id, record.id)
        if brk is None:
            raise AppException(
                code="NO_ACTIVE_BREAK",
                message="No active break found to end.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        now = datetime.now(UTC)
        brk.break_end_at = now
        brk.duration_minutes = max(0, int((now - brk.break_start_at).total_seconds() // 60))
        if payload.notes:
            brk.notes = payload.notes

        recalculate_session_metrics(record, tenant.organization)
        await self.repo.create_event(
            AttendanceEvent(
                organization_id=tenant.organization_id,
                attendance_record_id=record.id,
                employee_id=emp.id,
                event_type="break_end",
                occurred_at=now,
                actor_user_id=tenant.user.id,
                payload={"duration_minutes": brk.duration_minutes},
            )
        )
        await self.repo.session.commit()
        await self.repo.session.refresh(brk)
        return BreakRecordResponse.model_validate(brk)

    async def get_today(self, tenant: TenantContext) -> TodayAttendanceResponse:
        emp = await self._require_current_employee(tenant)
        now = datetime.now(UTC)
        today = org_local_date(now, tenant.organization.timezone)
        records = await self.repo.list_records_for_date(tenant.organization_id, emp.id, today)
        active = await self.repo.get_active_session(tenant.organization_id, emp.id)
        active_break = (
            await self.repo.get_active_break(tenant.organization_id, active.id)
            if active is not None
            else None
        )

        elapsed_work_seconds = 0
        elapsed_break_seconds = 0
        if active is not None:
            completed_break_secs = sum(
                b.duration_minutes * 60 for b in active.breaks if b.break_end_at is not None
            )
            current_break_secs = (
                max(0, int((now - active_break.break_start_at).total_seconds()))
                if active_break is not None
                else 0
            )
            elapsed_break_seconds = completed_break_secs + current_break_secs
            gross_secs = max(0, int((now - active.clock_in_at).total_seconds()))
            break_policy = (tenant.organization.settings or {}).get("break_policy", {})
            paid_breaks = bool(break_policy.get("paid_breaks", False))
            elapsed_work_seconds = (
                gross_secs if paid_breaks else max(0, gross_secs - elapsed_break_seconds)
            )

        return TodayAttendanceResponse(
            is_clocked_in=active is not None,
            is_on_break=active_break is not None,
            active_session=AttendanceRecordResponse.model_validate(active) if active else None,
            active_break=BreakRecordResponse.model_validate(active_break) if active_break else None,
            elapsed_work_seconds=elapsed_work_seconds,
            elapsed_break_seconds=elapsed_break_seconds,
            today_records=[AttendanceRecordResponse.model_validate(r) for r in records],
        )

    async def list_history(
        self,
        tenant: TenantContext,
        pagination: PaginationParams,
        *,
        employee_id: uuid.UUID | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        status_filter: str | None = None,
    ) -> PaginatedResponse[AttendanceRecordResponse]:
        # Employees without org-wide attendance:read can only query their own records
        if "attendance:read" not in tenant.permissions and not tenant.user.is_super_admin:
            emp = await self._require_current_employee(tenant)
            employee_id = emp.id

        items, total = await self.repo.list_history(
            tenant.organization_id,
            employee_id=employee_id,
            start_date=start_date,
            end_date=end_date,
            status=status_filter,
            offset=pagination.offset,
            limit=pagination.page_size,
        )
        return PaginatedResponse.build(
            items=[AttendanceRecordResponse.model_validate(r) for r in items],
            total=total,
            page=pagination.page,
            page_size=pagination.page_size,
        )

    async def correct_attendance(
        self,
        tenant: TenantContext,
        record_id: uuid.UUID,
        payload: AttendanceCorrectionRequest,
    ) -> AttendanceRecordResponse:
        record = await self.repo.get_record_by_id(tenant.organization_id, record_id)
        if record is None:
            raise AppException(
                code="ATTENDANCE_RECORD_NOT_FOUND",
                message="Attendance record not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        before_snapshot = {
            "clock_in_at": record.clock_in_at.isoformat(),
            "clock_out_at": record.clock_out_at.isoformat() if record.clock_out_at else None,
            "status": record.status,
        }

        if payload.clock_in_at is not None:
            record.clock_in_at = payload.clock_in_at
            record.work_date = org_local_date(payload.clock_in_at, tenant.organization.timezone)
        if payload.clock_out_at is not None:
            record.clock_out_at = payload.clock_out_at
        if record.clock_out_at is not None and record.clock_out_at < record.clock_in_at:
            raise AppException(
                code="INVALID_TIME_RANGE",
                message="clock_out_at cannot be earlier than clock_in_at.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        if payload.is_billable is not None:
            record.is_billable = payload.is_billable

        recalculate_session_metrics(record, tenant.organization)
        if payload.status is not None:
            record.status = payload.status

        now = datetime.now(UTC)
        await self.repo.create_event(
            AttendanceEvent(
                organization_id=tenant.organization_id,
                attendance_record_id=record.id,
                employee_id=record.employee_id,
                event_type="correction",
                occurred_at=now,
                actor_user_id=tenant.user.id,
                reason=payload.reason,
                payload={
                    "before": before_snapshot,
                    "after": {
                        "clock_in_at": record.clock_in_at.isoformat(),
                        "clock_out_at": (
                            record.clock_out_at.isoformat() if record.clock_out_at else None
                        ),
                        "status": record.status,
                    },
                },
            )
        )
        await self.repo.session.commit()
        refreshed = await self.repo.get_record_by_id(tenant.organization_id, record.id)
        return AttendanceRecordResponse.model_validate(refreshed or record)

    async def approve_attendance(
        self, tenant: TenantContext, record_id: uuid.UUID
    ) -> AttendanceRecordResponse:
        record = await self.repo.get_record_by_id(tenant.organization_id, record_id)
        if record is None:
            raise AppException(
                code="ATTENDANCE_RECORD_NOT_FOUND",
                message="Attendance record not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        now = datetime.now(UTC)
        record.approved_by_id = tenant.user.id
        record.approved_at = now

        await self.repo.create_event(
            AttendanceEvent(
                organization_id=tenant.organization_id,
                attendance_record_id=record.id,
                employee_id=record.employee_id,
                event_type="approval",
                occurred_at=now,
                actor_user_id=tenant.user.id,
            )
        )
        await self.repo.session.commit()
        refreshed = await self.repo.get_record_by_id(tenant.organization_id, record.id)
        return AttendanceRecordResponse.model_validate(refreshed or record)
