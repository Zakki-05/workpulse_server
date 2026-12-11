import uuid
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db
from app.dependencies.permissions import require_permissions
from app.dependencies.tenant import TenantContext
from app.modules.reports.repository import ReportsRepository
from app.modules.reports.schemas import (
    AttendanceReportRow,
    DashboardAnalyticsResponse,
    IntelligentAnalyticsResponse,
    WorkHoursReportRow,
)
from app.modules.reports.service import ReportsService

router = APIRouter(prefix="/reports", tags=["Reports & Analytics"])


def get_reports_service(db: AsyncSession = Depends(get_db)) -> ReportsService:
    return ReportsService(ReportsRepository(db))


@router.get("/dashboard", response_model=DashboardAnalyticsResponse)
async def get_dashboard_analytics(
    tenant: TenantContext = Depends(require_permissions("organizations:read")),
    service: ReportsService = Depends(get_reports_service),
) -> DashboardAnalyticsResponse:
    return await service.get_dashboard(tenant)


@router.get("/intelligent", response_model=IntelligentAnalyticsResponse)
async def get_intelligent_analytics(
    days: int = Query(default=30, ge=7, le=365),
    tenant: TenantContext = Depends(require_permissions("reports:read")),
    service: ReportsService = Depends(get_reports_service),
) -> IntelligentAnalyticsResponse:
    return await service.get_intelligent_analytics(tenant, days=days)


@router.get("/attendance", response_model=list[AttendanceReportRow])
async def get_attendance_report(
    start_date: date = Query(default_factory=lambda: date.today() - timedelta(days=7)),
    end_date: date = Query(default_factory=date.today),
    department_id: uuid.UUID | None = Query(default=None),
    employee_id: uuid.UUID | None = Query(default=None),
    tenant: TenantContext = Depends(require_permissions("reports:read")),
    service: ReportsService = Depends(get_reports_service),
) -> list[AttendanceReportRow]:
    return await service.get_attendance_report(
        tenant,
        start_date=start_date,
        end_date=end_date,
        department_id=department_id,
        employee_id=employee_id,
    )


@router.get("/work-hours", response_model=list[WorkHoursReportRow])
async def get_work_hours_report(
    start_date: date = Query(default_factory=lambda: date.today() - timedelta(days=7)),
    end_date: date = Query(default_factory=date.today),
    department_id: uuid.UUID | None = Query(default=None),
    employee_id: uuid.UUID | None = Query(default=None),
    tenant: TenantContext = Depends(require_permissions("reports:read")),
    service: ReportsService = Depends(get_reports_service),
) -> list[WorkHoursReportRow]:
    return await service.get_work_hours_report(
        tenant,
        start_date=start_date,
        end_date=end_date,
        department_id=department_id,
        employee_id=employee_id,
        only_overtime=False,
    )


@router.get("/overtime", response_model=list[WorkHoursReportRow])
async def get_overtime_report(
    start_date: date = Query(default_factory=lambda: date.today() - timedelta(days=7)),
    end_date: date = Query(default_factory=date.today),
    department_id: uuid.UUID | None = Query(default=None),
    employee_id: uuid.UUID | None = Query(default=None),
    tenant: TenantContext = Depends(require_permissions("reports:read")),
    service: ReportsService = Depends(get_reports_service),
) -> list[WorkHoursReportRow]:
    return await service.get_work_hours_report(
        tenant,
        start_date=start_date,
        end_date=end_date,
        department_id=department_id,
        employee_id=employee_id,
        only_overtime=True,
    )


@router.get("/export")
async def export_report(
    report_type: Literal["attendance", "work_hours", "overtime"] = Query(default="attendance"),
    fmt: Literal["csv", "excel", "pdf"] = Query(default="csv", alias="format"),
    start_date: date = Query(default_factory=lambda: date.today() - timedelta(days=7)),
    end_date: date = Query(default_factory=date.today),
    department_id: uuid.UUID | None = Query(default=None),
    employee_id: uuid.UUID | None = Query(default=None),
    tenant: TenantContext = Depends(require_permissions("reports:read")),
    service: ReportsService = Depends(get_reports_service),
) -> Response:
    content, media_type, filename = await service.export_report(
        tenant,
        report_type=report_type,
        fmt=fmt,
        start_date=start_date,
        end_date=end_date,
        department_id=department_id,
        employee_id=employee_id,
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
