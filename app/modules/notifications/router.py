import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException
from app.core.pagination import PaginatedResponse, PaginationParams
from app.database.session import get_db
from app.dependencies.permissions import require_permissions
from app.dependencies.tenant import TenantContext
from app.modules.auth.models import OrganizationMember, Role
from app.modules.employees.models import Employee
from app.modules.notifications.models import Notification
from app.modules.notifications.repository import NotificationRepository
from app.modules.notifications.schemas import (
    NotificationPreferenceResponse,
    NotificationPreferenceUpdateRequest,
    NotificationResponse,
    NotificationSendRequest,
    NotificationSendResponse,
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


@router.post(
    "/send",
    response_model=NotificationSendResponse,
    status_code=status.HTTP_201_CREATED,
)
async def send_notification(
    payload: NotificationSendRequest,
    tenant: TenantContext = Depends(require_permissions("employees:read")),
    db: AsyncSession = Depends(get_db),
) -> NotificationSendResponse:
    """Allow HR Admins, Managers, and Super Admins to post notifications within their org."""
    recipient_ids: set[uuid.UUID] = set()

    if payload.target == "employee":
        if not payload.recipient_employee_id:
            raise AppException(
                code="RECIPIENT_REQUIRED",
                message="Select an employee when sending to a specific employee.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        emp = (
            await db.execute(
                select(Employee).where(
                    Employee.id == payload.recipient_employee_id,
                    Employee.organization_id == tenant.organization_id,
                )
            )
        ).scalar_one_or_none()
        if emp is None or emp.user_id is None:
            raise AppException(
                code="RECIPIENT_NOT_FOUND",
                message="Employee not found or does not have a login account.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        recipient_ids.add(emp.user_id)
    elif payload.target == "admins":
        rows = (
            await db.execute(
                select(OrganizationMember.user_id)
                .join(Role, Role.id == OrganizationMember.role_id)
                .where(
                    OrganizationMember.organization_id == tenant.organization_id,
                    OrganizationMember.is_active.is_(True),
                    Role.name.in_(["SUPER_ADMIN", "HR_ADMIN", "MANAGER"]),
                )
            )
        ).scalars().all()
        recipient_ids.update(rows)
    else:
        rows = (
            await db.execute(
                select(OrganizationMember.user_id).where(
                    OrganizationMember.organization_id == tenant.organization_id,
                    OrganizationMember.is_active.is_(True),
                )
            )
        ).scalars().all()
        recipient_ids.update(rows)

    for uid in recipient_ids:
        db.add(
            Notification(
                organization_id=tenant.organization_id,
                user_id=uid,
                category=payload.category.lower(),
                title=payload.title.strip(),
                message=payload.message.strip(),
                is_read=False,
                payload={
                    "sender_user_id": str(tenant.user.id),
                    "sender_name": tenant.user.full_name,
                    "sender_role": tenant.role.name,
                },
            )
        )

    await db.commit()
    return NotificationSendResponse(sent_count=len(recipient_ids))
