from collections.abc import Callable

from fastapi import Depends, status

from app.core.exceptions import AppException
from app.dependencies.auth import get_current_user
from app.dependencies.tenant import TenantContext, get_tenant_context
from app.modules.auth.models import User


def require_permissions(*required_permissions: str) -> Callable[..., TenantContext]:
    """Dependency factory enforcing permission-based authorization within a tenant."""

    async def _guard(
        tenant: TenantContext = Depends(get_tenant_context),
    ) -> TenantContext:
        if tenant.user.is_super_admin:
            return tenant
        missing = [p for p in required_permissions if p not in tenant.permissions]
        if missing:
            raise AppException(
                code="PERMISSION_DENIED",
                message="You do not have permission to perform this action.",
                status_code=status.HTTP_403_FORBIDDEN,
                details={"missing_permissions": missing},
            )
        return tenant

    return _guard


async def require_super_admin(
    current_user: User = Depends(get_current_user),
) -> User:
    """Dependency restricting an endpoint to platform super administrators."""
    if not current_user.is_super_admin:
        raise AppException(
            code="SUPER_ADMIN_REQUIRED",
            message="Platform super administrator privileges are required.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return current_user
