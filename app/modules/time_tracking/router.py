import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db
from app.dependencies.permissions import require_permissions
from app.dependencies.tenant import TenantContext
from app.modules.attendance.repository import AttendanceRepository
from app.modules.time_tracking.repository import TimeTrackingRepository
from app.modules.time_tracking.schemas import LiveTimerResponse, TimeSummaryResponse
from app.modules.time_tracking.service import TimeTrackingService

router = APIRouter(prefix="/time-tracking", tags=["Time Tracking"])


def get_time_tracking_service(db: AsyncSession = Depends(get_db)) -> TimeTrackingService:
    return TimeTrackingService(TimeTrackingRepository(db), AttendanceRepository(db))


@router.get("/live", response_model=LiveTimerResponse)
async def get_live_timer(
    tenant: TenantContext = Depends(require_permissions("attendance:write")),
    service: TimeTrackingService = Depends(get_time_tracking_service),
) -> LiveTimerResponse:
    return await service.get_live_timer(tenant)


@router.get("/summary", response_model=TimeSummaryResponse)
async def get_time_summary(
    period: Literal["daily", "weekly", "monthly"] = Query(default="weekly"),
    reference_date: date | None = Query(default=None),
    employee_id: uuid.UUID | None = Query(default=None),
    tenant: TenantContext = Depends(require_permissions("organizations:read")),
    service: TimeTrackingService = Depends(get_time_tracking_service),
) -> TimeSummaryResponse:
    return await service.get_summary(
        tenant,
        period=period,
        reference_date=reference_date,
        employee_id=employee_id,
    )
