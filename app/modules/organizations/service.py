import uuid

from fastapi import status

from app.core.exceptions import AppException
from app.core.pagination import PaginatedResponse, PaginationParams
from app.modules.organizations.entitlements import get_plan_entitlements
from app.modules.organizations.models import Holiday, Organization, Subscription
from app.modules.organizations.repository import OrganizationRepository
from app.modules.organizations.schemas import (
    HolidayCreateRequest,
    HolidayResponse,
    OrganizationResponse,
    OrganizationSettingsSchema,
    OrganizationUpdateRequest,
    SubscriptionResponse,
    SubscriptionUpdateRequest,
)


class OrganizationService:
    """Business logic for organization profile, policies, holidays, and lifecycle."""

    def __init__(self, repo: OrganizationRepository) -> None:
        self.repo = repo

    async def get_current(self, org: Organization) -> OrganizationResponse:
        return OrganizationResponse.model_validate(org)

    async def update_current(
        self, org: Organization, payload: OrganizationUpdateRequest
    ) -> OrganizationResponse:
        if payload.name is not None:
            org.name = payload.name.strip()
        if payload.timezone is not None:
            org.timezone = payload.timezone
        await self.repo.session.commit()
        await self.repo.session.refresh(org)
        return OrganizationResponse.model_validate(org)

    async def update_settings(
        self, org: Organization, payload: OrganizationSettingsSchema
    ) -> OrganizationResponse:
        org.settings = payload.model_dump()
        await self.repo.session.commit()
        await self.repo.session.refresh(org)
        return OrganizationResponse.model_validate(org)

    async def list_holidays(
        self, org_id: uuid.UUID, *, year: int | None = None
    ) -> list[HolidayResponse]:
        holidays = await self.repo.list_holidays(org_id, year=year)
        return [HolidayResponse.model_validate(h) for h in holidays]

    async def create_holiday(
        self, org_id: uuid.UUID, payload: HolidayCreateRequest
    ) -> HolidayResponse:
        holiday = Holiday(
            organization_id=org_id,
            name=payload.name.strip(),
            holiday_date=payload.holiday_date,
            is_optional=payload.is_optional,
            description=payload.description,
        )
        await self.repo.create_holiday(holiday)
        await self.repo.session.commit()
        await self.repo.session.refresh(holiday)
        return HolidayResponse.model_validate(holiday)

    async def delete_holiday(self, org_id: uuid.UUID, holiday_id: uuid.UUID) -> None:
        holiday = await self.repo.get_holiday(org_id, holiday_id)
        if holiday is None:
            raise AppException(
                code="HOLIDAY_NOT_FOUND",
                message="Holiday not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        await self.repo.delete_holiday(holiday)
        await self.repo.session.commit()

    async def list_organizations(
        self, pagination: PaginationParams
    ) -> PaginatedResponse[OrganizationResponse]:
        items, total = await self.repo.list_all(
            offset=pagination.offset, limit=pagination.page_size
        )
        return PaginatedResponse.build(
            items=[OrganizationResponse.model_validate(o) for o in items],
            total=total,
            page=pagination.page,
            page_size=pagination.page_size,
        )

    async def set_organization_status(
        self, org_id: uuid.UUID, new_status: str
    ) -> OrganizationResponse:
        org = await self.repo.get_by_id(org_id)
        if org is None:
            raise AppException(
                code="ORGANIZATION_NOT_FOUND",
                message="Organization not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        org.status = new_status
        await self.repo.session.commit()
        await self.repo.session.refresh(org)
        return OrganizationResponse.model_validate(org)

    async def get_subscription(self, org_id: uuid.UUID) -> SubscriptionResponse:
        sub = await self.repo.get_subscription(org_id)
        if sub is None:
            ent = get_plan_entitlements("free")
            sub = Subscription(
                organization_id=org_id,
                plan=ent.plan,
                status="active",
                max_employees=ent.max_employees,
                geofencing_enabled=ent.geofencing_enabled,
                facial_verification_enabled=ent.facial_verification_enabled,
                advanced_analytics_enabled=ent.advanced_analytics_enabled,
            )
            await self.repo.create_subscription(sub)
            await self.repo.session.commit()
            await self.repo.session.refresh(sub)
        return SubscriptionResponse.model_validate(sub)

    async def update_subscription(
        self, org_id: uuid.UUID, payload: SubscriptionUpdateRequest
    ) -> SubscriptionResponse:
        ent = get_plan_entitlements(payload.plan)
        sub = await self.repo.get_subscription(org_id)
        if sub is None:
            sub = Subscription(organization_id=org_id)
            await self.repo.create_subscription(sub)
        sub.plan = ent.plan
        sub.status = "active"
        sub.max_employees = ent.max_employees
        sub.geofencing_enabled = ent.geofencing_enabled
        sub.facial_verification_enabled = ent.facial_verification_enabled
        sub.advanced_analytics_enabled = ent.advanced_analytics_enabled
        await self.repo.session.commit()
        await self.repo.session.refresh(sub)
        return SubscriptionResponse.model_validate(sub)
