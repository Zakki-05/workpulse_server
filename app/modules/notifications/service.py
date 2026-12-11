import uuid
from datetime import UTC, datetime

from fastapi import status

from app.core.exceptions import AppException
from app.core.pagination import PaginatedResponse, PaginationParams
from app.dependencies.tenant import TenantContext
from app.modules.notifications.models import NotificationPreference
from app.modules.notifications.repository import NotificationRepository
from app.modules.notifications.schemas import (
    NotificationPreferenceResponse,
    NotificationPreferenceUpdateRequest,
    NotificationResponse,
)


class NotificationService:
    """Business logic for in-app notifications and channel preferences."""

    def __init__(self, repo: NotificationRepository) -> None:
        self.repo = repo

    async def list_notifications(
        self,
        tenant: TenantContext,
        pagination: PaginationParams,
        *,
        unread_only: bool = False,
    ) -> PaginatedResponse[NotificationResponse]:
        items, total = await self.repo.list_for_user(
            tenant.organization_id,
            tenant.user.id,
            unread_only=unread_only,
            offset=pagination.offset,
            limit=pagination.page_size,
        )
        return PaginatedResponse.build(
            items=[NotificationResponse.model_validate(n) for n in items],
            total=total,
            page=pagination.page,
            page_size=pagination.page_size,
        )

    async def mark_read(
        self, tenant: TenantContext, notification_id: uuid.UUID
    ) -> NotificationResponse:
        notif = await self.repo.get_by_id(
            tenant.organization_id, tenant.user.id, notification_id
        )
        if notif is None:
            raise AppException(
                code="NOTIFICATION_NOT_FOUND",
                message="Notification not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if not notif.is_read:
            notif.is_read = True
            notif.read_at = datetime.now(UTC)
            await self.repo.session.commit()
        return NotificationResponse.model_validate(notif)

    async def mark_all_read(self, tenant: TenantContext) -> int:
        count = await self.repo.mark_all_read(tenant.organization_id, tenant.user.id)
        await self.repo.session.commit()
        return count

    async def get_preferences(self, tenant: TenantContext) -> NotificationPreferenceResponse:
        pref = await self.repo.get_preferences(tenant.organization_id, tenant.user.id)
        if pref is None:
            pref = NotificationPreference(
                organization_id=tenant.organization_id,
                user_id=tenant.user.id,
            )
            await self.repo.create_preferences(pref)
            await self.repo.session.commit()
            await self.repo.session.refresh(pref)
        return NotificationPreferenceResponse.model_validate(pref)

    async def update_preferences(
        self, tenant: TenantContext, payload: NotificationPreferenceUpdateRequest
    ) -> NotificationPreferenceResponse:
        pref = await self.repo.get_preferences(tenant.organization_id, tenant.user.id)
        if pref is None:
            pref = NotificationPreference(
                organization_id=tenant.organization_id,
                user_id=tenant.user.id,
            )
            await self.repo.create_preferences(pref)

        for field in (
            "in_app_enabled",
            "email_enabled",
            "attendance_reminders",
            "leave_alerts",
            "timesheet_alerts",
            "shift_alerts",
        ):
            val = getattr(payload, field)
            if val is not None:
                setattr(pref, field, val)

        await self.repo.session.commit()
        await self.repo.session.refresh(pref)
        return NotificationPreferenceResponse.model_validate(pref)
