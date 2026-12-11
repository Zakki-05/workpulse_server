import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import PaginatedResponse, PaginationParams
from app.database.session import get_db
from app.dependencies.permissions import require_permissions
from app.dependencies.tenant import TenantContext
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
from app.modules.leaves.service import LeaveService

router = APIRouter(prefix="/leaves", tags=["Leave Management"])


def get_leave_service(db: AsyncSession = Depends(get_db)) -> LeaveService:
    return LeaveService(LeaveRepository(db))


@router.get("/types", response_model=list[LeaveTypeResponse])
async def list_leave_types(
    tenant: TenantContext = Depends(require_permissions("organizations:read")),
    service: LeaveService = Depends(get_leave_service),
) -> list[LeaveTypeResponse]:
    return await service.list_leave_types(tenant.organization_id)


@router.post("/types", response_model=LeaveTypeResponse, status_code=status.HTTP_201_CREATED)
async def create_leave_type(
    payload: LeaveTypeCreateRequest,
    tenant: TenantContext = Depends(require_permissions("settings:manage")),
    service: LeaveService = Depends(get_leave_service),
) -> LeaveTypeResponse:
    return await service.create_leave_type(tenant.organization_id, payload)


@router.get("/balances", response_model=list[LeaveBalanceResponse])
async def list_leave_balances(
    employee_id: uuid.UUID | None = Query(default=None),
    year: int | None = Query(default=None, ge=2000, le=2100),
    tenant: TenantContext = Depends(require_permissions("organizations:read")),
    service: LeaveService = Depends(get_leave_service),
) -> list[LeaveBalanceResponse]:
    return await service.list_balances(tenant, employee_id=employee_id, year=year)


@router.post("/balances/allocate", response_model=LeaveBalanceResponse)
async def allocate_leave_balance(
    payload: LeaveBalanceAllocateRequest,
    tenant: TenantContext = Depends(require_permissions("settings:manage")),
    service: LeaveService = Depends(get_leave_service),
) -> LeaveBalanceResponse:
    return await service.allocate_balance(tenant.organization_id, payload)


@router.get("", response_model=PaginatedResponse[LeaveRequestResponse])
async def list_leaves(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    employee_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    tenant: TenantContext = Depends(require_permissions("organizations:read")),
    service: LeaveService = Depends(get_leave_service),
) -> PaginatedResponse[LeaveRequestResponse]:
    return await service.list_leaves(
        tenant,
        PaginationParams(page=page, page_size=page_size),
        employee_id=employee_id,
        status_filter=status_filter,
    )


@router.post("", response_model=LeaveRequestResponse, status_code=status.HTTP_201_CREATED)
async def apply_leave(
    payload: LeaveApplyRequest,
    tenant: TenantContext = Depends(require_permissions("leaves:apply")),
    service: LeaveService = Depends(get_leave_service),
) -> LeaveRequestResponse:
    return await service.apply_leave(tenant, payload)


@router.post("/{leave_id}/approve", response_model=LeaveRequestResponse)
async def approve_leave(
    leave_id: uuid.UUID,
    payload: LeaveReviewRequest = LeaveReviewRequest(),
    tenant: TenantContext = Depends(require_permissions("leaves:approve")),
    service: LeaveService = Depends(get_leave_service),
) -> LeaveRequestResponse:
    return await service.review_leave(tenant, leave_id, approve=True, payload=payload)


@router.post("/{leave_id}/reject", response_model=LeaveRequestResponse)
async def reject_leave(
    leave_id: uuid.UUID,
    payload: LeaveReviewRequest = LeaveReviewRequest(),
    tenant: TenantContext = Depends(require_permissions("leaves:approve")),
    service: LeaveService = Depends(get_leave_service),
) -> LeaveRequestResponse:
    return await service.review_leave(tenant, leave_id, approve=False, payload=payload)


@router.post("/{leave_id}/cancel", response_model=LeaveRequestResponse)
async def cancel_leave(
    leave_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permissions("leaves:apply")),
    service: LeaveService = Depends(get_leave_service),
) -> LeaveRequestResponse:
    return await service.cancel_leave(tenant, leave_id)
