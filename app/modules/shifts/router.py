import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db
from app.dependencies.permissions import require_permissions
from app.dependencies.tenant import TenantContext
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
from app.modules.shifts.service import ShiftService

router = APIRouter(prefix="/shifts", tags=["Shifts & Scheduling"])


def get_shift_service(db: AsyncSession = Depends(get_db)) -> ShiftService:
    return ShiftService(ShiftRepository(db))


@router.get("", response_model=list[ShiftResponse])
async def list_shifts(
    tenant: TenantContext = Depends(require_permissions("organizations:read")),
    service: ShiftService = Depends(get_shift_service),
) -> list[ShiftResponse]:
    return await service.list_shifts(tenant.organization_id)


@router.post("", response_model=ShiftResponse, status_code=status.HTTP_201_CREATED)
async def create_shift(
    payload: ShiftCreateRequest,
    tenant: TenantContext = Depends(require_permissions("shifts:write")),
    service: ShiftService = Depends(get_shift_service),
) -> ShiftResponse:
    return await service.create_shift(tenant.organization_id, payload)


@router.put("/{shift_id}", response_model=ShiftResponse)
async def update_shift(
    shift_id: uuid.UUID,
    payload: ShiftUpdateRequest,
    tenant: TenantContext = Depends(require_permissions("shifts:write")),
    service: ShiftService = Depends(get_shift_service),
) -> ShiftResponse:
    return await service.update_shift(tenant.organization_id, shift_id, payload)


@router.delete("/{shift_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_shift(
    shift_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permissions("shifts:write")),
    service: ShiftService = Depends(get_shift_service),
) -> None:
    await service.delete_shift(tenant.organization_id, shift_id)


@router.post(
    "/assignments", response_model=ShiftAssignmentResponse, status_code=status.HTTP_201_CREATED
)
async def assign_shift(
    payload: ShiftAssignRequest,
    tenant: TenantContext = Depends(require_permissions("shifts:write")),
    service: ShiftService = Depends(get_shift_service),
) -> ShiftAssignmentResponse:
    return await service.assign_shift(tenant, payload)


@router.get("/calendar", response_model=list[ShiftCalendarEntry])
async def get_shift_calendar(
    start_date: date = Query(...),
    end_date: date = Query(...),
    employee_id: uuid.UUID | None = Query(default=None),
    tenant: TenantContext = Depends(require_permissions("organizations:read")),
    service: ShiftService = Depends(get_shift_service),
) -> list[ShiftCalendarEntry]:
    return await service.get_calendar(
        tenant, start_date=start_date, end_date=end_date, employee_id=employee_id
    )


@router.post(
    "/change-requests",
    response_model=ShiftChangeResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_shift_change_request(
    payload: ShiftChangeCreateRequest,
    tenant: TenantContext = Depends(require_permissions("organizations:read")),
    service: ShiftService = Depends(get_shift_service),
) -> ShiftChangeResponse:
    return await service.request_shift_change(tenant, payload)


@router.post("/change-requests/{request_id}/approve", response_model=ShiftChangeResponse)
async def approve_shift_change_request(
    request_id: uuid.UUID,
    payload: ShiftChangeReviewRequest = ShiftChangeReviewRequest(),
    tenant: TenantContext = Depends(require_permissions("shifts:write")),
    service: ShiftService = Depends(get_shift_service),
) -> ShiftChangeResponse:
    return await service.review_shift_change(tenant, request_id, approve=True, payload=payload)


@router.post("/change-requests/{request_id}/reject", response_model=ShiftChangeResponse)
async def reject_shift_change_request(
    request_id: uuid.UUID,
    payload: ShiftChangeReviewRequest = ShiftChangeReviewRequest(),
    tenant: TenantContext = Depends(require_permissions("shifts:write")),
    service: ShiftService = Depends(get_shift_service),
) -> ShiftChangeResponse:
    return await service.review_shift_change(tenant, request_id, approve=False, payload=payload)
