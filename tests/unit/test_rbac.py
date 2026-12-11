import uuid

import pytest

from app.core.exceptions import AppException
from app.dependencies.permissions import require_permissions, require_super_admin
from app.dependencies.tenant import TenantContext
from app.modules.auth.models import OrganizationMember, Role, User
from app.modules.organizations.models import Organization


def _build_tenant_context(
    *,
    role_name: str = "EMPLOYEE",
    permissions: set[str] | None = None,
    is_super_admin: bool = False,
) -> TenantContext:
    org = Organization(id=uuid.uuid4(), name="Acme", slug="acme", timezone="UTC", status="active")
    user = User(
        id=uuid.uuid4(),
        email="emp@acme.com",
        password_hash="hash",
        full_name="Emp",
        is_active=True,
        is_verified=True,
        is_super_admin=is_super_admin,
    )
    role = Role(id=uuid.uuid4(), name=role_name, is_system=True)
    member = OrganizationMember(
        id=uuid.uuid4(),
        organization_id=org.id,
        user_id=user.id,
        role_id=role.id,
        is_active=True,
    )
    return TenantContext(
        user=user,
        organization=org,
        member=member,
        role=role,
        permissions=frozenset(permissions or set()),
    )


@pytest.mark.asyncio
async def test_require_permissions_allows_matching_and_denies_missing() -> None:
    guard = require_permissions("attendance:write", "leaves:apply")
    ctx_ok = _build_tenant_context(permissions={"attendance:write", "leaves:apply"})
    assert await guard(ctx_ok) is ctx_ok

    ctx_denied = _build_tenant_context(permissions={"attendance:write"})
    with pytest.raises(AppException) as exc:
        await guard(ctx_denied)
    assert exc.value.code == "PERMISSION_DENIED"
    assert exc.value.status_code == 403
    assert exc.value.details["missing_permissions"] == ["leaves:apply"]


@pytest.mark.asyncio
async def test_require_super_admin_enforced() -> None:
    regular = User(
        id=uuid.uuid4(),
        email="user@acme.com",
        password_hash="hash",
        full_name="User",
        is_active=True,
        is_verified=True,
        is_super_admin=False,
    )
    with pytest.raises(AppException) as exc:
        await require_super_admin(regular)
    assert exc.value.code == "SUPER_ADMIN_REQUIRED"
    assert exc.value.status_code == 403
