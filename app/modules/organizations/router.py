import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import PaginatedResponse, PaginationParams
from app.database.session import get_db
from app.dependencies.permissions import require_permissions, require_super_admin
from app.dependencies.tenant import TenantContext
from app.modules.auth.models import User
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
from app.modules.organizations.service import OrganizationService

router = APIRouter(prefix="/organizations", tags=["Organizations"])


def get_org_service(db: AsyncSession = Depends(get_db)) -> OrganizationService:
    return OrganizationService(OrganizationRepository(db))


@router.get("/current", response_model=OrganizationResponse)
async def get_current_organization(
    tenant: TenantContext = Depends(require_permissions("organizations:read")),
    service: OrganizationService = Depends(get_org_service),
) -> OrganizationResponse:
    return await service.get_current(tenant.organization)


@router.put("/current", response_model=OrganizationResponse)
async def update_current_organization(
    payload: OrganizationUpdateRequest,
    tenant: TenantContext = Depends(require_permissions("organizations:write")),
    service: OrganizationService = Depends(get_org_service),
) -> OrganizationResponse:
    return await service.update_current(tenant.organization, payload)


@router.put("/current/settings", response_model=OrganizationResponse)
async def update_organization_settings(
    payload: OrganizationSettingsSchema,
    tenant: TenantContext = Depends(require_permissions("settings:manage")),
    service: OrganizationService = Depends(get_org_service),
) -> OrganizationResponse:
    return await service.update_settings(tenant.organization, payload)


@router.get("/holidays", response_model=list[HolidayResponse])
async def list_holidays(
    year: int | None = Query(default=None, ge=2000, le=2100),
    tenant: TenantContext = Depends(require_permissions("organizations:read")),
    service: OrganizationService = Depends(get_org_service),
) -> list[HolidayResponse]:
    return await service.list_holidays(tenant.organization_id, year=year)


@router.post("/holidays", response_model=HolidayResponse, status_code=status.HTTP_201_CREATED)
async def create_holiday(
    payload: HolidayCreateRequest,
    tenant: TenantContext = Depends(require_permissions("settings:manage")),
    service: OrganizationService = Depends(get_org_service),
) -> HolidayResponse:
    return await service.create_holiday(tenant.organization_id, payload)


@router.delete("/holidays/{holiday_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_holiday(
    holiday_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permissions("settings:manage")),
    service: OrganizationService = Depends(get_org_service),
) -> None:
    await service.delete_holiday(tenant.organization_id, holiday_id)


@router.get("/subscription", response_model=SubscriptionResponse)
async def get_subscription(
    tenant: TenantContext = Depends(require_permissions("organizations:read")),
    service: OrganizationService = Depends(get_org_service),
) -> SubscriptionResponse:
    return await service.get_subscription(tenant.organization_id)


@router.put("/subscription", response_model=SubscriptionResponse)
async def update_subscription(
    payload: SubscriptionUpdateRequest,
    tenant: TenantContext = Depends(require_permissions("settings:manage")),
    _admin: User = Depends(require_super_admin),
    service: OrganizationService = Depends(get_org_service),
) -> SubscriptionResponse:
    return await service.update_subscription(tenant.organization_id, payload)


@router.get("", response_model=PaginatedResponse[OrganizationResponse])
async def list_all_organizations(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _admin: User = Depends(require_super_admin),
    service: OrganizationService = Depends(get_org_service),
) -> PaginatedResponse[OrganizationResponse]:
    return await service.list_organizations(PaginationParams(page=page, page_size=page_size))


@router.post("/{org_id}/suspend", response_model=OrganizationResponse)
async def suspend_organization(
    org_id: uuid.UUID,
    _admin: User = Depends(require_super_admin),
    service: OrganizationService = Depends(get_org_service),
) -> OrganizationResponse:
    return await service.set_organization_status(org_id, "suspended")


@router.post("/{org_id}/activate", response_model=OrganizationResponse)
async def activate_organization(
    org_id: uuid.UUID,
    _admin: User = Depends(require_super_admin),
    service: OrganizationService = Depends(get_org_service),
) -> OrganizationResponse:
    return await service.set_organization_status(org_id, "active")
