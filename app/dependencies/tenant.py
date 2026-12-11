import uuid
from dataclasses import dataclass

from fastapi import Depends, Header, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException
from app.database.session import get_db
from app.dependencies.auth import get_current_user
from app.modules.auth.models import OrganizationMember, Role, User
from app.modules.auth.repository import AuthRepository
from app.modules.organizations.models import Organization


@dataclass(frozen=True, slots=True)
class TenantContext:
    """Validated multi-tenant execution context for the current request."""

    user: User
    organization: Organization
    member: OrganizationMember
    role: Role
    permissions: frozenset[str]

    @property
    def organization_id(self) -> uuid.UUID:
        return self.organization.id


async def get_tenant_context(
    x_organization_id: str | None = Header(default=None, alias="X-Organization-ID"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TenantContext:
    """Resolve and verify tenant membership and organization status."""
    if not x_organization_id:
        raise AppException(
            code="MISSING_ORGANIZATION_HEADER",
            message="X-Organization-ID header is required.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    try:
        org_id = uuid.UUID(x_organization_id)
    except ValueError as exc:
        raise AppException(
            code="INVALID_ORGANIZATION_ID",
            message="X-Organization-ID must be a valid UUID.",
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc

    repo = AuthRepository(db)
    result = await repo.get_membership_with_permissions(current_user.id, org_id)
    if result is None:
        raise AppException(
            code="TENANT_ACCESS_DENIED",
            message="You do not have access to this organization.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    member, org, role, perms = result
    if not member.is_active:
        raise AppException(
            code="MEMBERSHIP_INACTIVE",
            message="Your membership in this organization is inactive.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    if org.status != "active":
        raise AppException(
            code="ORGANIZATION_SUSPENDED",
            message="This organization is currently suspended.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    return TenantContext(
        user=current_user,
        organization=org,
        member=member,
        role=role,
        permissions=frozenset(perms),
    )
