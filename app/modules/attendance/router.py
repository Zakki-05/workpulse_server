import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import PaginatedResponse, PaginationParams
from app.database.session import get_db
from app.dependencies.permissions import require_permissions
from app.dependencies.tenant import TenantContext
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
from app.modules.attendance.service import AttendanceService

router = APIRouter(prefix="/attendance", tags=["Attendance"])


def get_attendance_service(db: AsyncSession = Depends(get_db)) -> AttendanceService:
    return AttendanceService(AttendanceRepository(db))


@router.post("/clock-in", response_model=AttendanceRecordResponse)
async def clock_in(
    payload: ClockInRequest,
    tenant: TenantContext = Depends(require_permissions("attendance:write")),
    service: AttendanceService = Depends(get_attendance_service),
) -> AttendanceRecordResponse:
    return await service.clock_in(tenant, payload)


@router.post("/clock-out", response_model=AttendanceRecordResponse)
async def clock_out(
    payload: ClockOutRequest,
    tenant: TenantContext = Depends(require_permissions("attendance:write")),
    service: AttendanceService = Depends(get_attendance_service),
) -> AttendanceRecordResponse:
    return await service.clock_out(tenant, payload)


@router.post("/break/start", response_model=BreakRecordResponse)
async def start_break(
    payload: BreakStartRequest,
    tenant: TenantContext = Depends(require_permissions("attendance:write")),
    service: AttendanceService = Depends(get_attendance_service),
) -> BreakRecordResponse:
    return await service.start_break(tenant, payload)


@router.post("/break/end", response_model=BreakRecordResponse)
async def end_break(
    payload: BreakEndRequest,
    tenant: TenantContext = Depends(require_permissions("attendance:write")),
    service: AttendanceService = Depends(get_attendance_service),
) -> BreakRecordResponse:
    return await service.end_break(tenant, payload)


@router.get("/today", response_model=TodayAttendanceResponse)
async def get_today_attendance(
    tenant: TenantContext = Depends(require_permissions("attendance:write")),
    service: AttendanceService = Depends(get_attendance_service),
) -> TodayAttendanceResponse:
    return await service.get_today(tenant)


@router.get("/history", response_model=PaginatedResponse[AttendanceRecordResponse])
async def get_attendance_history(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    employee_id: uuid.UUID | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    tenant: TenantContext = Depends(require_permissions("organizations:read")),
    service: AttendanceService = Depends(get_attendance_service),
) -> PaginatedResponse[AttendanceRecordResponse]:
    return await service.list_history(
        tenant,
        PaginationParams(page=page, page_size=page_size),
        employee_id=employee_id,
        start_date=start_date,
        end_date=end_date,
        status_filter=status_filter,
    )


@router.post("/{record_id}/correct", response_model=AttendanceRecordResponse)
async def correct_attendance(
    record_id: uuid.UUID,
    payload: AttendanceCorrectionRequest,
    tenant: TenantContext = Depends(require_permissions("attendance:approve")),
    service: AttendanceService = Depends(get_attendance_service),
) -> AttendanceRecordResponse:
    return await service.correct_attendance(tenant, record_id, payload)


@router.post("/{record_id}/approve", response_model=AttendanceRecordResponse)
async def approve_attendance(
    record_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permissions("attendance:approve")),
    service: AttendanceService = Depends(get_attendance_service),
) -> AttendanceRecordResponse:
    return await service.approve_attendance(tenant, record_id)
