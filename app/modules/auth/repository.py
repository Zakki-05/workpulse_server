import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.modules.auth.models import (
    AuditLog,
    OrganizationMember,
    RefreshToken,
    Role,
    RolePermission,
    User,
    VerificationToken,
)
from app.modules.organizations.models import Organization


class AuthRepository:
    """Data-access layer for authentication, RBAC, sessions, and audit logs."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_user_by_email(self, email: str) -> User | None:
        stmt = select(User).where(User.email == email.lower(), User.deleted_at.is_(None))
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_user_by_id(self, user_id: uuid.UUID) -> User | None:
        stmt = select(User).where(User.id == user_id, User.deleted_at.is_(None))
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def create_user(self, user: User) -> User:
        self.session.add(user)
        await self.session.flush()
        return user

    async def get_role_by_name(self, name: str) -> Role | None:
        stmt = select(Role).where(Role.name == name)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def create_organization(self, org: Organization) -> Organization:
        self.session.add(org)
        await self.session.flush()
        return org

    async def get_organization_by_slug(self, slug: str) -> Organization | None:
        stmt = select(Organization).where(
            Organization.slug == slug,
            Organization.deleted_at.is_(None),
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def create_membership(self, member: OrganizationMember) -> OrganizationMember:
        self.session.add(member)
        await self.session.flush()
        return member

    async def get_user_memberships(
        self, user_id: uuid.UUID
    ) -> list[tuple[OrganizationMember, Organization, Role]]:
        stmt = (
            select(OrganizationMember, Organization, Role)
            .join(Organization, Organization.id == OrganizationMember.organization_id)
            .join(Role, Role.id == OrganizationMember.role_id)
            .where(
                OrganizationMember.user_id == user_id,
                Organization.deleted_at.is_(None),
            )
        )
        return list((await self.session.execute(stmt)).all())

    async def get_membership_with_permissions(
        self,
        user_id: uuid.UUID,
        organization_id: uuid.UUID,
    ) -> tuple[OrganizationMember, Organization, Role, set[str]] | None:
        stmt = (
            select(OrganizationMember, Organization, Role)
            .join(Organization, Organization.id == OrganizationMember.organization_id)
            .join(Role, Role.id == OrganizationMember.role_id)
            .options(selectinload(Role.permissions).selectinload(RolePermission.permission))
            .where(
                OrganizationMember.user_id == user_id,
                OrganizationMember.organization_id == organization_id,
                Organization.deleted_at.is_(None),
            )
        )
        row = (await self.session.execute(stmt)).first()
        if row is None:
            return None
        member, org, role = row
        perms = {rp.permission.code for rp in role.permissions}
        return member, org, role, perms

    async def create_refresh_token(self, token: RefreshToken) -> RefreshToken:
        self.session.add(token)
        await self.session.flush()
        return token

    async def get_refresh_token_by_hash(self, token_hash: str) -> RefreshToken | None:
        stmt = select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def revoke_token_family(self, family_id: uuid.UUID) -> None:
        now = datetime.now(UTC)
        stmt = (
            update(RefreshToken)
            .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        await self.session.execute(stmt)

    async def revoke_all_user_tokens(self, user_id: uuid.UUID) -> None:
        now = datetime.now(UTC)
        stmt = (
            update(RefreshToken)
            .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        await self.session.execute(stmt)

    async def list_user_sessions(self, user_id: uuid.UUID) -> list[RefreshToken]:
        stmt = (
            select(RefreshToken)
            .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
            .order_by(RefreshToken.created_at.desc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def get_user_session_by_id(
        self, user_id: uuid.UUID, session_id: uuid.UUID
    ) -> RefreshToken | None:
        stmt = select(RefreshToken).where(
            RefreshToken.id == session_id,
            RefreshToken.user_id == user_id,
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def create_verification_token(self, token: VerificationToken) -> VerificationToken:
        self.session.add(token)
        await self.session.flush()
        return token

    async def get_verification_token(
        self, token_hash: str, purpose: str
    ) -> VerificationToken | None:
        stmt = select(VerificationToken).where(
            VerificationToken.token_hash == token_hash,
            VerificationToken.purpose == purpose,
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def write_audit_log(
        self,
        *,
        action: str,
        resource_type: str,
        resource_id: str | None = None,
        organization_id: uuid.UUID | None = None,
        actor_user_id: uuid.UUID | None = None,
        details: dict[str, Any] | None = None,
        ip_address: str | None = None,
        request_id: str | None = None,
    ) -> None:
        log = AuditLog(
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            details=details or {},
            ip_address=ip_address,
            request_id=request_id,
        )
        self.session.add(log)
        await self.session.flush()
