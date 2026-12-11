import uuid
from datetime import UTC, date, datetime, timedelta

from fastapi import status

from app.core.exceptions import AppException
from app.core.pagination import PaginatedResponse, PaginationParams
from app.dependencies.tenant import TenantContext
from app.modules.leaves.models import LeaveBalance, LeaveRequest, LeaveType
from app.modules.leaves.repository import LeaveRepository
from app.modules.leaves.schemas import (
    LeaveApplyRequest,
    LeaveBalanceAllocateRequest,
    LeaveBalanceResponse,
    LeaveRequestResponse,
    LeaveReviewRequest,
    LeaveTypeCreateRequest,
    LeaveTypeResponse,
)


def calculate_leave_days(
    start_date: date,
    end_date: date,
    *,
    is_half_day: bool,
    working_days: list[int],
    holiday_dates: set[date],
) -> float:
    """Compute chargeable leave days excluding organization weekends and holidays."""
    if is_half_day:
        if start_date != end_date:
            raise AppException(
                code="INVALID_HALF_DAY_RANGE",
                message="Half-day leave must start and end on the same date.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        return 0.5

    days = 0.0
    cursor = start_date
    while cursor <= end_date:
        if cursor.isoweekday() in working_days and cursor not in holiday_dates:
            days += 1.0
        cursor += timedelta(days=1)
    return days


class LeaveService:
    """Business logic for leave types, balances, applications, and approval workflows."""

    def __init__(self, repo: LeaveRepository) -> None:
        self.repo = repo

    async def list_leave_types(self, org_id: uuid.UUID) -> list[LeaveTypeResponse]:
        items = await self.repo.list_leave_types(org_id)
        return [LeaveTypeResponse.model_validate(lt) for lt in items]

    async def create_leave_type(
        self, org_id: uuid.UUID, payload: LeaveTypeCreateRequest
    ) -> LeaveTypeResponse:
        lt = LeaveType(
            organization_id=org_id,
            name=payload.name.strip(),
            code=payload.code.strip().upper(),
            default_days_per_year=payload.default_days_per_year,
            is_paid=payload.is_paid,
            requires_approval=payload.requires_approval,
            allow_half_day=payload.allow_half_day,
            is_active=True,
        )
        await self.repo.create_leave_type(lt)
        await self.repo.session.commit()
        await self.repo.session.refresh(lt)
        return LeaveTypeResponse.model_validate(lt)

    async def allocate_balance(
        self, org_id: uuid.UUID, payload: LeaveBalanceAllocateRequest
    ) -> LeaveBalanceResponse:
        if await self.repo.get_employee_by_id(org_id, payload.employee_id) is None:
            raise AppException(
                code="EMPLOYEE_NOT_FOUND",
                message="Employee not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if await self.repo.get_leave_type(org_id, payload.leave_type_id) is None:
            raise AppException(
                code="LEAVE_TYPE_NOT_FOUND",
                message="Leave type not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        balance = await self.repo.get_balance(
            org_id, payload.employee_id, payload.leave_type_id, payload.year
        )
        if balance is None:
            balance = LeaveBalance(
                organization_id=org_id,
                employee_id=payload.employee_id,
                leave_type_id=payload.leave_type_id,
                year=payload.year,
                allocated_days=payload.allocated_days,
                carried_forward_days=payload.carried_forward_days,
                used_days=0.0,
                pending_days=0.0,
            )
            await self.repo.create_balance(balance)
        else:
            balance.allocated_days = payload.allocated_days
            balance.carried_forward_days = payload.carried_forward_days

        await self.repo.session.commit()
        await self.repo.session.refresh(balance)
        return LeaveBalanceResponse.model_validate(balance)

    async def list_balances(
        self,
        tenant: TenantContext,
        *,
        employee_id: uuid.UUID | None = None,
        year: int | None = None,
    ) -> list[LeaveBalanceResponse]:
        target_year = year or datetime.now(UTC).year
        if employee_id is None or (
            "leaves:read" not in tenant.permissions and not tenant.user.is_super_admin
        ):
            emp = await self.repo.get_employee_by_user(tenant.organization_id, tenant.user.id)
            if emp is None:
                return []
            employee_id = emp.id

        balances = await self.repo.list_balances(tenant.organization_id, employee_id, target_year)
        return [LeaveBalanceResponse.model_validate(b) for b in balances]

    async def apply_leave(
        self, tenant: TenantContext, payload: LeaveApplyRequest
    ) -> LeaveRequestResponse:
        if payload.end_date < payload.start_date:
            raise AppException(
                code="INVALID_DATE_RANGE",
                message="end_date cannot be before start_date.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        emp = await self.repo.get_employee_by_user(tenant.organization_id, tenant.user.id)
        if emp is None:
            raise AppException(
                code="EMPLOYEE_PROFILE_NOT_FOUND",
                message="Employee profile not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        lt = await self.repo.get_leave_type(tenant.organization_id, payload.leave_type_id)
        if lt is None or not lt.is_active:
            raise AppException(
                code="LEAVE_TYPE_NOT_FOUND",
                message="Leave type not found or inactive.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if payload.is_half_day and not lt.allow_half_day:
            raise AppException(
                code="HALF_DAY_NOT_ALLOWED",
                message="Half-day leave is not allowed for this category.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        overlap = await self.repo.find_overlapping_leave(
            tenant.organization_id, emp.id, payload.start_date, payload.end_date
        )
        if overlap is not None:
            raise AppException(
                code="OVERLAPPING_LEAVE_REQUEST",
                message="You already have a pending or approved leave covering these dates.",
                status_code=status.HTTP_409_CONFLICT,
            )

        working_days = (tenant.organization.settings or {}).get("working_days", [1, 2, 3, 4, 5])
        holiday_dates = await self.repo.list_holiday_dates(
            tenant.organization_id, payload.start_date, payload.end_date
        )
        total_days = calculate_leave_days(
            payload.start_date,
            payload.end_date,
            is_half_day=payload.is_half_day,
            working_days=working_days,
            holiday_dates=holiday_dates,
        )
        if total_days <= 0:
            raise AppException(
                code="NO_WORKING_DAYS_IN_RANGE",
                message="Selected date range contains only weekends or holidays.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        balance = await self.repo.get_balance(
            tenant.organization_id, emp.id, lt.id, payload.start_date.year
        )
        if lt.is_paid:
            if balance is None:
                balance = LeaveBalance(
                    organization_id=tenant.organization_id,
                    employee_id=emp.id,
                    leave_type_id=lt.id,
                    year=payload.start_date.year,
                    allocated_days=lt.default_days_per_year,
                    used_days=0.0,
                    pending_days=0.0,
                    carried_forward_days=0.0,
                )
                await self.repo.create_balance(balance)
            if balance.available_days < total_days:
                raise AppException(
                    code="INSUFFICIENT_LEAVE_BALANCE",
                    message="Insufficient leave balance for this request.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                    details={"available_days": balance.available_days, "requested": total_days},
                )

        initial_status = "pending" if lt.requires_approval else "approved"
        if balance is not None:
            if initial_status == "pending":
                balance.pending_days += total_days
            else:
                balance.used_days += total_days

        req = LeaveRequest(
            organization_id=tenant.organization_id,
            employee_id=emp.id,
            leave_type_id=lt.id,
            start_date=payload.start_date,
            end_date=payload.end_date,
            total_days=total_days,
            is_half_day=payload.is_half_day,
            reason=payload.reason.strip(),
            status=initial_status,
        )
        await self.repo.create_leave_request(req)
        await self.repo.session.commit()
        await self.repo.session.refresh(req)
        return LeaveRequestResponse.model_validate(req)

    async def _assert_can_review(self, tenant: TenantContext, req: LeaveRequest) -> None:
        if tenant.user.is_super_admin or tenant.role.name in {"SUPER_ADMIN", "HR_ADMIN"}:
            return
        reviewer_emp = await self.repo.get_employee_by_user(tenant.organization_id, tenant.user.id)
        target_emp = await self.repo.get_employee_by_id(tenant.organization_id, req.employee_id)
        if (
            reviewer_emp is None
            or target_emp is None
            or target_emp.id == reviewer_emp.id
            or target_emp.manager_id != reviewer_emp.id
        ):
            raise AppException(
                code="UNAUTHORIZED_LEAVE_APPROVAL",
                message="You are not authorized to approve or reject this leave request.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

    async def review_leave(
        self,
        tenant: TenantContext,
        leave_id: uuid.UUID,
        *,
        approve: bool,
        payload: LeaveReviewRequest,
    ) -> LeaveRequestResponse:
        req = await self.repo.get_leave_request(tenant.organization_id, leave_id)
        if req is None:
            raise AppException(
                code="LEAVE_REQUEST_NOT_FOUND",
                message="Leave request not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        await self._assert_can_review(tenant, req)

        if req.status != "pending":
            raise AppException(
                code="INVALID_STATUS_TRANSITION",
                message="Only pending leave requests can be reviewed.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        balance = await self.repo.get_balance(
            tenant.organization_id, req.employee_id, req.leave_type_id, req.start_date.year
        )
        if balance is not None:
            balance.pending_days = max(0.0, balance.pending_days - req.total_days)
            if approve:
                balance.used_days += req.total_days

        req.status = "approved" if approve else "rejected"
        req.reviewed_by_id = tenant.user.id
        req.reviewed_at = datetime.now(UTC)
        req.review_comment = payload.comment
        await self.repo.session.commit()
        await self.repo.session.refresh(req)
        return LeaveRequestResponse.model_validate(req)

    async def cancel_leave(
        self, tenant: TenantContext, leave_id: uuid.UUID
    ) -> LeaveRequestResponse:
        req = await self.repo.get_leave_request(tenant.organization_id, leave_id)
        if req is None:
            raise AppException(
                code="LEAVE_REQUEST_NOT_FOUND",
                message="Leave request not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        emp = await self.repo.get_employee_by_user(tenant.organization_id, tenant.user.id)
        if emp is None or (
            req.employee_id != emp.id
            and tenant.role.name not in {"SUPER_ADMIN", "HR_ADMIN"}
            and not tenant.user.is_super_admin
        ):
            raise AppException(
                code="FORBIDDEN",
                message="You cannot cancel another employee's leave request.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        if req.status not in {"pending", "approved"}:
            raise AppException(
                code="INVALID_STATUS_TRANSITION",
                message="Only pending or approved leave requests can be cancelled.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        balance = await self.repo.get_balance(
            tenant.organization_id, req.employee_id, req.leave_type_id, req.start_date.year
        )
        if balance is not None:
            if req.status == "pending":
                balance.pending_days = max(0.0, balance.pending_days - req.total_days)
            elif req.status == "approved":
                balance.used_days = max(0.0, balance.used_days - req.total_days)

        req.status = "cancelled"
        await self.repo.session.commit()
        await self.repo.session.refresh(req)
        return LeaveRequestResponse.model_validate(req)

    async def list_leaves(
        self,
        tenant: TenantContext,
        pagination: PaginationParams,
        *,
        employee_id: uuid.UUID | None = None,
        status_filter: str | None = None,
    ) -> PaginatedResponse[LeaveRequestResponse]:
        if "leaves:read" not in tenant.permissions and not tenant.user.is_super_admin:
            emp = await self.repo.get_employee_by_user(tenant.organization_id, tenant.user.id)
            if emp is None:
                return PaginatedResponse.build(
                    items=[], total=0, page=pagination.page, page_size=pagination.page_size
                )
            employee_id = emp.id

        items, total = await self.repo.list_leave_requests(
            tenant.organization_id,
            employee_id=employee_id,
            status=status_filter,
            offset=pagination.offset,
            limit=pagination.page_size,
        )
        return PaginatedResponse.build(
            items=[LeaveRequestResponse.model_validate(r) for r in items],
            total=total,
            page=pagination.page,
            page_size=pagination.page_size,
        )
