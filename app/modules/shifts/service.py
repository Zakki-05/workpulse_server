import uuid
from datetime import UTC, date, datetime, timedelta

from fastapi import status

from app.core.exceptions import AppException
from app.core.timezone import org_local_datetime, parse_hhmm
from app.dependencies.tenant import TenantContext
from app.modules.shifts.models import Shift, ShiftAssignment, ShiftChangeRequest
from app.modules.shifts.repository import ShiftRepository
from app.modules.shifts.schemas import (
    ShiftAssignmentResponse,
    ShiftAssignRequest,
    ShiftCalendarEntry,
    ShiftChangeCreateRequest,
    ShiftChangeResponse,
    ShiftChangeReviewRequest,
    ShiftCreateRequest,
    ShiftResponse,
    ShiftUpdateRequest,
)


def compute_shift_window_utc(
    shift_date: date, shift: Shift, fallback_timezone: str
) -> tuple[datetime, datetime]:
    """Compute exact UTC start and end datetimes for a shift, handling overnight spans."""
    tz_name = shift.timezone or fallback_timezone or "UTC"
    start_utc = org_local_datetime(shift_date, shift.start_time, tz_name)
    end_date = shift_date + timedelta(days=1) if shift.is_overnight else shift_date
    end_utc = org_local_datetime(end_date, shift.end_time, tz_name)
    if end_utc <= start_utc:
        end_utc = org_local_datetime(shift_date + timedelta(days=1), shift.end_time, tz_name)
    return start_utc, end_utc


class ShiftService:
    """Business logic for shifts, assignments, calendars, and shift change requests."""

    def __init__(self, repo: ShiftRepository) -> None:
        self.repo = repo

    async def list_shifts(self, org_id: uuid.UUID) -> list[ShiftResponse]:
        items = await self.repo.list_shifts(org_id)
        return [ShiftResponse.model_validate(s) for s in items]

    async def create_shift(
        self, org_id: uuid.UUID, payload: ShiftCreateRequest
    ) -> ShiftResponse:
        inferred_overnight = parse_hhmm(payload.end_time) <= parse_hhmm(payload.start_time)
        is_overnight = (
            payload.is_overnight if payload.is_overnight is not None else inferred_overnight
        )
        shift = Shift(
            organization_id=org_id,
            name=payload.name.strip(),
            code=payload.code.strip().upper() if payload.code else None,
            start_time=payload.start_time,
            end_time=payload.end_time,
            is_overnight=is_overnight,
            grace_period_minutes=payload.grace_period_minutes,
            break_duration_minutes=payload.break_duration_minutes,
            working_days=payload.working_days,
            rotation_pattern=payload.rotation_pattern,
            timezone=payload.timezone,
            is_active=True,
        )
        await self.repo.create_shift(shift)
        await self.repo.session.commit()
        await self.repo.session.refresh(shift)
        return ShiftResponse.model_validate(shift)

    async def update_shift(
        self, org_id: uuid.UUID, shift_id: uuid.UUID, payload: ShiftUpdateRequest
    ) -> ShiftResponse:
        shift = await self.repo.get_shift(org_id, shift_id)
        if shift is None:
            raise AppException(
                code="SHIFT_NOT_FOUND",
                message="Shift not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        for field in (
            "name",
            "code",
            "start_time",
            "end_time",
            "is_overnight",
            "grace_period_minutes",
            "break_duration_minutes",
            "working_days",
            "rotation_pattern",
            "timezone",
            "is_active",
        ):
            val = getattr(payload, field)
            if val is not None:
                setattr(shift, field, val.strip() if isinstance(val, str) else val)

        if payload.is_overnight is None and (
            payload.start_time is not None or payload.end_time is not None
        ):
            shift.is_overnight = parse_hhmm(shift.end_time) <= parse_hhmm(shift.start_time)

        await self.repo.session.commit()
        await self.repo.session.refresh(shift)
        return ShiftResponse.model_validate(shift)

    async def delete_shift(self, org_id: uuid.UUID, shift_id: uuid.UUID) -> None:
        shift = await self.repo.get_shift(org_id, shift_id)
        if shift is None:
            raise AppException(
                code="SHIFT_NOT_FOUND",
                message="Shift not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        shift.deleted_at = datetime.now(UTC)
        shift.is_active = False
        await self.repo.session.commit()

    async def assign_shift(
        self, tenant: TenantContext, payload: ShiftAssignRequest
    ) -> ShiftAssignmentResponse:
        if payload.effective_to is not None and payload.effective_to < payload.effective_from:
            raise AppException(
                code="INVALID_DATE_RANGE",
                message="effective_to cannot be before effective_from.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        shift = await self.repo.get_shift(tenant.organization_id, payload.shift_id)
        if shift is None:
            raise AppException(
                code="SHIFT_NOT_FOUND",
                message="Shift not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        emp = await self.repo.get_employee_by_id(tenant.organization_id, payload.employee_id)
        if emp is None:
            raise AppException(
                code="EMPLOYEE_NOT_FOUND",
                message="Employee not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        overlap = await self.repo.find_overlapping_assignment(
            tenant.organization_id,
            payload.employee_id,
            payload.effective_from,
            payload.effective_to,
        )
        if overlap is not None:
            raise AppException(
                code="SHIFT_ASSIGNMENT_OVERLAP",
                message="Employee already has an active shift assignment overlapping these dates.",
                status_code=status.HTTP_409_CONFLICT,
            )

        assignment = ShiftAssignment(
            organization_id=tenant.organization_id,
            shift_id=shift.id,
            employee_id=emp.id,
            effective_from=payload.effective_from,
            effective_to=payload.effective_to,
            is_recurring=payload.is_recurring,
            status="active",
            assigned_by_id=tenant.user.id,
        )
        await self.repo.create_assignment(assignment)
        await self.repo.session.commit()
        await self.repo.session.refresh(assignment)
        return ShiftAssignmentResponse.model_validate(assignment)

    async def get_calendar(
        self,
        tenant: TenantContext,
        *,
        start_date: date,
        end_date: date,
        employee_id: uuid.UUID | None = None,
    ) -> list[ShiftCalendarEntry]:
        if end_date < start_date or (end_date - start_date).days > 62:
            raise AppException(
                code="INVALID_CALENDAR_RANGE",
                message="Calendar range must be between 1 and 62 days.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        if "shifts:read" not in tenant.permissions and not tenant.user.is_super_admin:
            emp = await self.repo.get_employee_by_user(tenant.organization_id, tenant.user.id)
            if emp is None:
                return []
            employee_id = emp.id

        assignments = await self.repo.list_assignments_in_range(
            tenant.organization_id, start_date, end_date, employee_id=employee_id
        )
        entries: list[ShiftCalendarEntry] = []
        cursor = start_date
        while cursor <= end_date:
            iso_day = cursor.isoweekday()
            for assign in assignments:
                if assign.effective_from > cursor:
                    continue
                if assign.effective_to is not None and assign.effective_to < cursor:
                    continue
                shift = assign.shift
                if not shift or shift.deleted_at is not None:
                    continue
                if assign.is_recurring and iso_day not in shift.working_days:
                    continue
                if not assign.is_recurring and cursor != assign.effective_from:
                    continue
                start_utc, end_utc = compute_shift_window_utc(
                    cursor, shift, tenant.organization.timezone
                )
                entries.append(
                    ShiftCalendarEntry(
                        shift_date=cursor,
                        employee_id=assign.employee_id,
                        shift_id=shift.id,
                        shift_name=shift.name,
                        is_overnight=shift.is_overnight,
                        timezone=shift.timezone or tenant.organization.timezone,
                        start_at_utc=start_utc,
                        end_at_utc=end_utc,
                    )
                )
            cursor += timedelta(days=1)
        return entries

    async def request_shift_change(
        self, tenant: TenantContext, payload: ShiftChangeCreateRequest
    ) -> ShiftChangeResponse:
        emp = await self.repo.get_employee_by_user(tenant.organization_id, tenant.user.id)
        if emp is None:
            raise AppException(
                code="EMPLOYEE_PROFILE_NOT_FOUND",
                message="Employee profile not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        req_shift = await self.repo.get_shift(tenant.organization_id, payload.requested_shift_id)
        if req_shift is None:
            raise AppException(
                code="SHIFT_NOT_FOUND",
                message="Requested shift not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        current = await self.repo.find_overlapping_assignment(
            tenant.organization_id, emp.id, payload.requested_date, payload.requested_date
        )
        req = ShiftChangeRequest(
            organization_id=tenant.organization_id,
            employee_id=emp.id,
            current_shift_id=current.shift_id if current else None,
            requested_shift_id=req_shift.id,
            requested_date=payload.requested_date,
            reason=payload.reason,
            status="pending",
        )
        await self.repo.create_change_request(req)
        await self.repo.session.commit()
        await self.repo.session.refresh(req)
        return ShiftChangeResponse.model_validate(req)

    async def review_shift_change(
        self,
        tenant: TenantContext,
        request_id: uuid.UUID,
        *,
        approve: bool,
        payload: ShiftChangeReviewRequest,
    ) -> ShiftChangeResponse:
        req = await self.repo.get_change_request(tenant.organization_id, request_id)
        if req is None:
            raise AppException(
                code="SHIFT_CHANGE_NOT_FOUND",
                message="Shift change request not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if req.status != "pending":
            raise AppException(
                code="INVALID_STATUS_TRANSITION",
                message="Only pending shift change requests can be reviewed.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        req.status = "approved" if approve else "rejected"
        req.reviewed_by_id = tenant.user.id
        req.reviewed_at = datetime.now(UTC)
        req.review_comment = payload.comment

        if approve:
            existing = await self.repo.find_overlapping_assignment(
                tenant.organization_id,
                req.employee_id,
                req.requested_date,
                req.requested_date,
            )
            if (
                existing is not None
                and not existing.is_recurring
                and existing.effective_from == req.requested_date
                and existing.effective_to == req.requested_date
            ):
                existing.shift_id = req.requested_shift_id
                existing.assigned_by_id = tenant.user.id
            else:
                override = ShiftAssignment(
                    organization_id=tenant.organization_id,
                    shift_id=req.requested_shift_id,
                    employee_id=req.employee_id,
                    effective_from=req.requested_date,
                    effective_to=req.requested_date,
                    is_recurring=False,
                    status="active",
                    assigned_by_id=tenant.user.id,
                )
                await self.repo.create_assignment(override)

        await self.repo.session.commit()
        await self.repo.session.refresh(req)
        return ShiftChangeResponse.model_validate(req)
