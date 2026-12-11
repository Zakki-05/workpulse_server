from fastapi import APIRouter

from app.modules.attendance.router import router as attendance_router
from app.modules.auth.router import router as auth_router
from app.modules.employees.router import router as employees_router
from app.modules.organizations.router import router as organizations_router
from app.modules.time_tracking.router import router as time_tracking_router

api_router = APIRouter()
api_router.include_router(auth_router)
api_router.include_router(organizations_router)
api_router.include_router(employees_router)
api_router.include_router(attendance_router)
api_router.include_router(time_tracking_router)


@api_router.get("/health", tags=["Health"])
async def health_check() -> dict[str, str]:
    """Liveness check for API v1."""
    return {"status": "ok", "service": "workpulse-api"}
