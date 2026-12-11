import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import PaginatedResponse, PaginationParams
from app.database.session import get_db
from app.dependencies.permissions import require_permissions
from app.dependencies.tenant import TenantContext
from app.modules.timesheets.repository import TimesheetRepository
from app.modules.timesheets.schemas import (
    TimesheetGenerateRequest,
    TimesheetRejectRequest,
    TimesheetResponse,
)
from app.modules.timesheets.service import TimesheetService

router = APIRouter(prefix="/timesheets", tags=["Timesheets"])


def get_timesheet_service(db: AsyncSession = Depends(get_db)) -> TimesheetService:
    return TimesheetService(TimesheetRepository(db))


@router.get("", response_model=PaginatedResponse[TimesheetResponse])
async def list_timesheets(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    employee_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    tenant: TenantContext = Depends(require_permissions("organizations:read")),
    service: TimesheetService = Depends(get_timesheet_service),
) -> PaginatedResponse[TimesheetResponse]:
    return await service.list_timesheets(
        tenant,
        PaginationParams(page=page, page_size=page_size),
        employee_id=employee_id,
        status_filter=status_filter,
    )


@router.post("/generate", response_model=TimesheetResponse)
async def generate_timesheet(
    payload: TimesheetGenerateRequest,
    tenant: TenantContext = Depends(require_permissions("timesheets:submit")),
    service: TimesheetService = Depends(get_timesheet_service),
) -> TimesheetResponse:
    return await service.generate(tenant, payload)


@router.get("/{timesheet_id}", response_model=TimesheetResponse)
async def get_timesheet(
    timesheet_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permissions("organizations:read")),
    service: TimesheetService = Depends(get_timesheet_service),
) -> TimesheetResponse:
    return await service.get_timesheet(tenant, timesheet_id)


@router.post("/{timesheet_id}/submit", response_model=TimesheetResponse)
async def submit_timesheet(
    timesheet_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permissions("timesheets:submit")),
    service: TimesheetService = Depends(get_timesheet_service),
) -> TimesheetResponse:
    return await service.submit(tenant, timesheet_id)


@router.post("/{timesheet_id}/approve", response_model=TimesheetResponse)
async def approve_timesheet(
    timesheet_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permissions("timesheets:approve")),
    service: TimesheetService = Depends(get_timesheet_service),
) -> TimesheetResponse:
    return await service.approve(tenant, timesheet_id)


@router.post("/{timesheet_id}/reject", response_model=TimesheetResponse)
async def reject_timesheet(
    timesheet_id: uuid.UUID,
    payload: TimesheetRejectRequest,
    tenant: TenantContext = Depends(require_permissions("timesheets:approve")),
    service: TimesheetService = Depends(get_timesheet_service),
) -> TimesheetResponse:
    return await service.reject(tenant, timesheet_id, payload)


@router.post("/{timesheet_id}/lock", response_model=TimesheetResponse)
async def lock_timesheet(
    timesheet_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permissions("timesheets:approve")),
    service: TimesheetService = Depends(get_timesheet_service),
) -> TimesheetResponse:
    return await service.lock(tenant, timesheet_id)


@router.get("/{timesheet_id}/export")
async def export_timesheet(
    timesheet_id: uuid.UUID,
    fmt: Literal["excel", "pdf"] = Query(default="excel", alias="format"),
    tenant: TenantContext = Depends(require_permissions("organizations:read")),
    service: TimesheetService = Depends(get_timesheet_service),
) -> Response:
    content, media_type, filename = await service.export(tenant, timesheet_id, fmt)
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
