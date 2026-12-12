from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.auth.models import Permission, Role, RolePermission

ROLE_PERMISSIONS_MAP: dict[str, list[str]] = {
    "SUPER_ADMIN": [
        "platform:manage",
        "organizations:manage",
        "organizations:read",
        "organizations:write",
        "employees:read",
        "employees:write",
        "departments:manage",
        "attendance:read",
        "attendance:write",
        "attendance:approve",
        "shifts:read",
        "shifts:write",
        "leaves:read",
        "leaves:apply",
        "leaves:approve",
        "timesheets:read",
        "timesheets:submit",
        "timesheets:approve",
        "reports:read",
        "reports:export",
        "notifications:read",
        "settings:manage",
        "payroll:read",
        "payroll:manage",
        "expenses:read",
        "expenses:submit",
        "expenses:approve",
    ],
    "HR_ADMIN": [
        "organizations:read",
        "organizations:write",
        "employees:read",
        "employees:write",
        "departments:manage",
        "attendance:read",
        "attendance:write",
        "attendance:approve",
        "shifts:read",
        "shifts:write",
        "leaves:read",
        "leaves:apply",
        "leaves:approve",
        "timesheets:read",
        "timesheets:submit",
        "timesheets:approve",
        "reports:read",
        "reports:export",
        "notifications:read",
        "settings:manage",
        "payroll:read",
        "payroll:manage",
        "expenses:read",
        "expenses:submit",
        "expenses:approve",
    ],
    "MANAGER": [
        "organizations:read",
        "employees:read",
        "attendance:read",
        "attendance:write",
        "attendance:approve",
        "shifts:read",
        "leaves:read",
        "leaves:apply",
        "leaves:approve",
        "timesheets:read",
        "timesheets:submit",
        "timesheets:approve",
        "reports:read",
        "notifications:read",
        "payroll:read",
        "expenses:read",
        "expenses:submit",
        "expenses:approve",
    ],
    "EMPLOYEE": [
        "organizations:read",
        "attendance:read_own",
        "attendance:write",
        "shifts:read_own",
        "leaves:read_own",
        "leaves:apply",
        "timesheets:read_own",
        "timesheets:submit",
        "notifications:read",
        "payroll:read_own",
        "expenses:read_own",
        "expenses:submit",
    ],
}


async def seed_rbac(session: AsyncSession) -> dict[str, Role]:
    """Idempotently seed system roles and permissions."""
    all_codes = {code for codes in ROLE_PERMISSIONS_MAP.values() for code in codes}
    existing_perms = {
        p.code: p
        for p in (await session.execute(select(Permission))).scalars().all()
    }
    for code in sorted(all_codes):
        if code not in existing_perms:
            module = code.split(":", 1)[0]
            perm = Permission(code=code, module=module, description=f"Permission {code}")
            session.add(perm)
            existing_perms[code] = perm
    await session.flush()

    existing_roles = {
        r.name: r
        for r in (await session.execute(select(Role))).scalars().all()
    }
    for role_name, perm_codes in ROLE_PERMISSIONS_MAP.items():
        role = existing_roles.get(role_name)
        if role is None:
            role = Role(name=role_name, description=f"System role {role_name}", is_system=True)
            session.add(role)
            await session.flush()
            existing_roles[role_name] = role

        current_perm_ids = {
            rp.permission_id
            for rp in (
                await session.execute(
                    select(RolePermission).where(RolePermission.role_id == role.id)
                )
            )
            .scalars()
            .all()
        }
        for code in perm_codes:
            perm = existing_perms[code]
            if perm.id not in current_perm_ids:
                session.add(RolePermission(role_id=role.id, permission_id=perm.id))

    await session.flush()
    return existing_roles
