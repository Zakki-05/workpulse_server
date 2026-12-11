import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import PaginatedResponse, PaginationParams
from app.database.session import get_db
from app.dependencies.permissions import require_permissions
from app.dependencies.tenant import TenantContext
from app.modules.notifications.repository import NotificationRepository
from app.modules.notifications.schemas import (
    NotificationPreferenceResponse,
    NotificationPreferenceUpdateRequest,
    NotificationResponse,
)
from app.modules.notifications.service import NotificationService

router = APIRouter(prefix="/notifications", tags=["Notifications"])


def get_notification_service(db: AsyncSession = Depends(get_db)) -> NotificationService:
    return NotificationService(NotificationRepository(db))


@router.get("", response_model=PaginatedResponse[NotificationResponse])
async def list_notifications(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    unread_only: bool = Query(default=False),
    tenant: TenantContext = Depends(require_permissions("notifications:read")),
    service: NotificationService = Depends(get_notification_service),
) -> PaginatedResponse[NotificationResponse]:
    return await service.list_notifications(
        tenant,
        PaginationParams(page=page, page_size=page_size),
        unread_only=unread_only,
    )


@router.post("/{notification_id}/read", response_model=NotificationResponse)
async def mark_notification_read(
    notification_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permissions("notifications:read")),
    service: NotificationService = Depends(get_notification_service),
) -> NotificationResponse:
    return await service.mark_read(tenant, notification_id)


@router.post("/read-all")
async def mark_all_notifications_read(
    tenant: TenantContext = Depends(require_permissions("notifications:read")),
    service: NotificationService = Depends(get_notification_service),
) -> dict[str, int]:
    updated = await service.mark_all_read(tenant)
    return {"updated": updated}


@router.get("/preferences", response_model=NotificationPreferenceResponse)
async def get_notification_preferences(
    tenant: TenantContext = Depends(require_permissions("notifications:read")),
    service: NotificationService = Depends(get_notification_service),
) -> NotificationPreferenceResponse:
    return await service.get_preferences(tenant)


@router.put("/preferences", response_model=NotificationPreferenceResponse)
async def update_notification_preferences(
    payload: NotificationPreferenceUpdateRequest,
    tenant: TenantContext = Depends(require_permissions("notifications:read")),
    service: NotificationService = Depends(get_notification_service),
) -> NotificationPreferenceResponse:
    return await service.update_preferences(tenant, payload)
