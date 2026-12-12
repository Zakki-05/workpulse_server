from fastapi import APIRouter

from app.modules.attendance.router import router as attendance_router
from app.modules.auth.router import router as auth_router
from app.modules.employees.router import router as employees_router
from app.modules.expenses.router import router as expenses_router
from app.modules.leaves.router import router as leaves_router
from app.modules.notifications.router import router as notifications_router
from app.modules.organizations.router import router as organizations_router
from app.modules.payroll.router import router as payroll_router
from app.modules.reports.router import router as reports_router
from app.modules.shifts.router import router as shifts_router
from app.modules.time_tracking.router import router as time_tracking_router
from app.modules.timesheets.router import router as timesheets_router

api_router = APIRouter()
api_router.include_router(auth_router)
api_router.include_router(organizations_router)
api_router.include_router(employees_router)
api_router.include_router(attendance_router)
api_router.include_router(time_tracking_router)
api_router.include_router(shifts_router)
api_router.include_router(leaves_router)
api_router.include_router(timesheets_router)
api_router.include_router(payroll_router)
api_router.include_router(expenses_router)
api_router.include_router(reports_router)
api_router.include_router(notifications_router)


@api_router.get("/health", tags=["Health"])
async def health_check() -> dict[str, str]:
    """Liveness check for API v1."""
    return {"status": "ok", "service": "workpulse-api"}
