import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import status

from app.core.exceptions import AppException
from app.core.pagination import PaginatedResponse, PaginationParams
from app.dependencies.tenant import TenantContext
from app.integrations.exports.service import export_excel_bytes, export_pdf_bytes
from app.modules.time_tracking.service import compute_period_bounds
from app.modules.timesheets.models import Timesheet, TimesheetEntry
from app.modules.timesheets.repository import TimesheetRepository
from app.modules.timesheets.schemas import (
    TimesheetGenerateRequest,
    TimesheetRejectRequest,
    TimesheetResponse,
)


class TimesheetService:
    """Business logic for timesheet generation, review, locking, and exports."""

    def __init__(self, repo: TimesheetRepository) -> None:
        self.repo = repo

    async def generate(
        self, tenant: TenantContext, payload: TimesheetGenerateRequest
    ) -> TimesheetResponse:
        if payload.employee_id is None or (
            "timesheets:approve" not in tenant.permissions and not tenant.user.is_super_admin
        ):
            emp = await self.repo.get_employee_by_user(tenant.organization_id, tenant.user.id)
            if emp is None:
                raise AppException(
                    code="EMPLOYEE_PROFILE_NOT_FOUND",
                    message="Employee profile not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            target_emp_id = emp.id
        else:
            target_emp_id = payload.employee_id

        start_date, end_date = compute_period_bounds(payload.period_type, payload.reference_date)
        existing = await self.repo.get_by_period(
            tenant.organization_id, target_emp_id, payload.period_type, start_date, end_date
        )
        if existing is not None and existing.status in {"approved", "locked"}:
            raise AppException(
                code="TIMESHEET_LOCKED",
                message="Approved or locked timesheets cannot be regenerated.",
                status_code=status.HTTP_409_CONFLICT,
            )

        records = await self.repo.get_completed_attendance_in_range(
            tenant.organization_id, target_emp_id, start_date, end_date
        )

        if existing is None:
            ts = Timesheet(
                organization_id=tenant.organization_id,
                employee_id=target_emp_id,
                period_type=payload.period_type,
                start_date=start_date,
                end_date=end_date,
                status="draft",
                entries=[],
            )
            await self.repo.create_timesheet(ts)
        else:
            ts = existing
            ts.entries.clear()

        reg_total = 0
        ot_total = 0
        brk_total = 0
        bill_total = 0

        for rec in records:
            regular = max(0, rec.total_work_minutes - rec.overtime_minutes)
            entry = TimesheetEntry(
                organization_id=tenant.organization_id,
                timesheet_id=ts.id,
                attendance_record_id=rec.id,
                work_date=rec.work_date,
                regular_minutes=regular,
                overtime_minutes=rec.overtime_minutes,
                break_minutes=rec.total_break_minutes,
                billable_minutes=rec.billable_minutes,
                notes=rec.notes,
            )
            ts.entries.append(entry)
            reg_total += regular
            ot_total += rec.overtime_minutes
            brk_total += rec.total_break_minutes
            bill_total += rec.billable_minutes

        ts.total_regular_minutes = reg_total
        ts.total_overtime_minutes = ot_total
        ts.total_break_minutes = brk_total
        ts.total_billable_minutes = bill_total

        await self.repo.session.commit()
        refreshed = await self.repo.get_by_id(tenant.organization_id, ts.id)
        return TimesheetResponse.model_validate(refreshed or ts)

    async def list_timesheets(
        self,
        tenant: TenantContext,
        pagination: PaginationParams,
        *,
        employee_id: uuid.UUID | None = None,
        status_filter: str | None = None,
    ) -> PaginatedResponse[TimesheetResponse]:
        if "timesheets:read" not in tenant.permissions and not tenant.user.is_super_admin:
            emp = await self.repo.get_employee_by_user(tenant.organization_id, tenant.user.id)
            if emp is None:
                return PaginatedResponse.build(
                    items=[], total=0, page=pagination.page, page_size=pagination.page_size
                )
            employee_id = emp.id

        items, total = await self.repo.list_timesheets(
            tenant.organization_id,
            employee_id=employee_id,
            status=status_filter,
            offset=pagination.offset,
            limit=pagination.page_size,
        )
        return PaginatedResponse.build(
            items=[TimesheetResponse.model_validate(t) for t in items],
            total=total,
            page=pagination.page,
            page_size=pagination.page_size,
        )

    async def _assert_can_view(self, tenant: TenantContext, ts: Timesheet) -> None:
        if "timesheets:read" in tenant.permissions or tenant.user.is_super_admin:
            return
        emp = await self.repo.get_employee_by_user(tenant.organization_id, tenant.user.id)
        if emp is None or ts.employee_id != emp.id:
            raise AppException(
                code="FORBIDDEN",
                message="You are not authorized to access this timesheet.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

    async def get_timesheet(
        self, tenant: TenantContext, timesheet_id: uuid.UUID
    ) -> TimesheetResponse:
        ts = await self.repo.get_by_id(tenant.organization_id, timesheet_id)
        if ts is None:
            raise AppException(
                code="TIMESHEET_NOT_FOUND",
                message="Timesheet not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        await self._assert_can_view(tenant, ts)
        return TimesheetResponse.model_validate(ts)

    async def submit(self, tenant: TenantContext, timesheet_id: uuid.UUID) -> TimesheetResponse:
        ts = await self.repo.get_by_id(tenant.organization_id, timesheet_id)
        if ts is None:
            raise AppException(
                code="TIMESHEET_NOT_FOUND",
                message="Timesheet not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if "timesheets:approve" not in tenant.permissions and not tenant.user.is_super_admin:
            emp = await self.repo.get_employee_by_user(tenant.organization_id, tenant.user.id)
            if emp is None or ts.employee_id != emp.id:
                raise AppException(
                    code="FORBIDDEN",
                    message="You can only submit your own timesheet.",
                    status_code=status.HTTP_403_FORBIDDEN,
                )
        if ts.status not in {"draft", "rejected"}:
            raise AppException(
                code="INVALID_STATUS_TRANSITION",
                message="Only draft or rejected timesheets can be submitted.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        ts.status = "submitted"
        ts.submitted_at = datetime.now(UTC)
        ts.rejection_comment = None
        await self.repo.session.commit()
        return TimesheetResponse.model_validate(ts)

    async def approve(self, tenant: TenantContext, timesheet_id: uuid.UUID) -> TimesheetResponse:
        ts = await self.repo.get_by_id(tenant.organization_id, timesheet_id)
        if ts is None:
            raise AppException(
                code="TIMESHEET_NOT_FOUND",
                message="Timesheet not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if not tenant.user.is_super_admin and tenant.role.name != "SUPER_ADMIN":
            emp = await self.repo.get_employee_by_user(tenant.organization_id, tenant.user.id)
            if emp is not None and ts.employee_id == emp.id:
                raise AppException(
                    code="SELF_APPROVAL_FORBIDDEN",
                    message="You cannot approve your own timesheet.",
                    status_code=status.HTTP_403_FORBIDDEN,
                )
        if ts.status != "submitted":
            raise AppException(
                code="INVALID_STATUS_TRANSITION",
                message="Only submitted timesheets can be approved.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        ts.status = "approved"
        ts.reviewed_by_id = tenant.user.id
        ts.reviewed_at = datetime.now(UTC)
        await self.repo.session.commit()
        return TimesheetResponse.model_validate(ts)

    async def reject(
        self, tenant: TenantContext, timesheet_id: uuid.UUID, payload: TimesheetRejectRequest
    ) -> TimesheetResponse:
        ts = await self.repo.get_by_id(tenant.organization_id, timesheet_id)
        if ts is None:
            raise AppException(
                code="TIMESHEET_NOT_FOUND",
                message="Timesheet not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if ts.status != "submitted":
            raise AppException(
                code="INVALID_STATUS_TRANSITION",
                message="Only submitted timesheets can be rejected.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        ts.status = "rejected"
        ts.reviewed_by_id = tenant.user.id
        ts.reviewed_at = datetime.now(UTC)
        ts.rejection_comment = payload.comment
        await self.repo.session.commit()
        return TimesheetResponse.model_validate(ts)

    async def lock(self, tenant: TenantContext, timesheet_id: uuid.UUID) -> TimesheetResponse:
        ts = await self.repo.get_by_id(tenant.organization_id, timesheet_id)
        if ts is None:
            raise AppException(
                code="TIMESHEET_NOT_FOUND",
                message="Timesheet not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if ts.status != "approved":
            raise AppException(
                code="INVALID_STATUS_TRANSITION",
                message="Only approved timesheets can be locked.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        ts.status = "locked"
        ts.locked_by_id = tenant.user.id
        ts.locked_at = datetime.now(UTC)
        await self.repo.session.commit()
        return TimesheetResponse.model_validate(ts)

    async def export(
        self,
        tenant: TenantContext,
        timesheet_id: uuid.UUID,
        fmt: Literal["excel", "pdf"],
    ) -> tuple[bytes, str, str]:
        ts = await self.repo.get_by_id(tenant.organization_id, timesheet_id)
        if ts is None:
            raise AppException(
                code="TIMESHEET_NOT_FOUND",
                message="Timesheet not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        await self._assert_can_view(tenant, ts)

        headers = ["Work Date", "Regular (min)", "Overtime (min)", "Break (min)", "Billable (min)"]
        rows = [
            [
                e.work_date.isoformat(),
                e.regular_minutes,
                e.overtime_minutes,
                e.break_minutes,
                e.billable_minutes,
            ]
            for e in ts.entries
        ]
        rows.append(
            [
                "TOTAL",
                ts.total_regular_minutes,
                ts.total_overtime_minutes,
                ts.total_break_minutes,
                ts.total_billable_minutes,
            ]
        )
        title = f"Timesheet {ts.start_date} to {ts.end_date} ({ts.status})"
        if fmt == "excel":
            content = export_excel_bytes("Timesheet", headers, rows)
            return (
                content,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                f"timesheet_{ts.start_date}_{ts.end_date}.xlsx",
            )
        content = export_pdf_bytes(title, headers, rows)
        return content, "application/pdf", f"timesheet_{ts.start_date}_{ts.end_date}.pdf"
