import re
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import status

from app.core.config import get_settings
from app.core.exceptions import AppException
from app.core.security import (
    create_access_token,
    generate_opaque_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.modules.auth.models import OrganizationMember, RefreshToken, User, VerificationToken
from app.modules.auth.repository import AuthRepository
from app.modules.auth.schemas import (
    LoginRequest,
    LogoutRequest,
    MembershipResponse,
    RegisterRequest,
    RegisterResponse,
    ResetPasswordRequest,
    SessionResponse,
    TokenResponse,
    UserResponse,
)
from app.modules.auth.seed import seed_rbac
from app.modules.employees.models import Employee
from app.modules.organizations.models import Organization


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or f"org-{uuid.uuid4().hex[:8]}"


class AuthService:
    """Business logic for authentication, token rotation, and session management."""

    def __init__(self, repo: AuthRepository) -> None:
        self.repo = repo
        self.settings = get_settings()

    async def register(
        self,
        payload: RegisterRequest,
        *,
        ip_address: str | None = None,
        request_id: str | None = None,
    ) -> RegisterResponse:
        existing = await self.repo.get_user_by_email(payload.email)
        if existing is not None:
            raise AppException(
                code="EMAIL_ALREADY_REGISTERED",
                message="An account with this email already exists.",
                status_code=status.HTTP_409_CONFLICT,
            )

        roles = await seed_rbac(self.repo.session)

        user = User(
            email=payload.email.lower(),
            password_hash=hash_password(payload.password),
            full_name=payload.full_name.strip(),
            is_active=True,
            is_verified=False,
        )
        await self.repo.create_user(user)

        org_id: uuid.UUID | None = None
        if payload.organization_name:
            base_slug = _slugify(payload.organization_name)
            slug = base_slug
            if await self.repo.get_organization_by_slug(slug) is not None:
                slug = f"{base_slug}-{uuid.uuid4().hex[:6]}"
            org = Organization(
                name=payload.organization_name.strip(),
                slug=slug,
                timezone=payload.organization_timezone,
                status="active",
            )
            await self.repo.create_organization(org)
            org_id = org.id

            hr_role = roles["HR_ADMIN"]
            await self.repo.create_membership(
                OrganizationMember(
                    organization_id=org.id,
                    user_id=user.id,
                    role_id=hr_role.id,
                    is_active=True,
                )
            )
            self.repo.session.add(
                Employee(
                    organization_id=org.id,
                    user_id=user.id,
                    employee_code="EMP-0001",
                    full_name=user.full_name,
                    email=user.email,
                    designation="Administrator",
                    employment_status="active",
                )
            )

        raw_verify_token = generate_opaque_token(32)
        await self.repo.create_verification_token(
            VerificationToken(
                user_id=user.id,
                token_hash=hash_token(raw_verify_token),
                purpose="email_verify",
                expires_at=datetime.now(UTC) + timedelta(hours=24),
            )
        )

        await self.repo.write_audit_log(
            action="auth.register",
            resource_type="user",
            resource_id=str(user.id),
            organization_id=org_id,
            actor_user_id=user.id,
            ip_address=ip_address,
            request_id=request_id,
        )
        await self.repo.session.commit()

        exposed_token = raw_verify_token if self.settings.APP_ENV != "production" else None
        return RegisterResponse(
            user=UserResponse.model_validate(user),
            organization_id=org_id,
            verification_token=exposed_token,
        )

    async def login(
        self,
        payload: LoginRequest,
        *,
        user_agent: str | None = None,
        ip_address: str | None = None,
        request_id: str | None = None,
    ) -> TokenResponse:
        user = await self.repo.get_user_by_email(payload.email)
        if user is None or not verify_password(payload.password, user.password_hash):
            raise AppException(
                code="INVALID_CREDENTIALS",
                message="Invalid email or password.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        if not user.is_active:
            raise AppException(
                code="ACCOUNT_INACTIVE",
                message="Your account has been deactivated.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        now = datetime.now(UTC)
        user.last_login_at = now

        refresh_days = (
            self.settings.REFRESH_TOKEN_REMEMBER_DAYS
            if payload.remember_me
            else self.settings.REFRESH_TOKEN_EXPIRE_DAYS
        )
        raw_refresh = generate_opaque_token(48)
        family_id = uuid.uuid4()

        await self.repo.create_refresh_token(
            RefreshToken(
                user_id=user.id,
                token_hash=hash_token(raw_refresh),
                family_id=family_id,
                expires_at=now + timedelta(days=refresh_days),
                user_agent=user_agent[:512] if user_agent else None,
                ip_address=ip_address,
            )
        )

        await self.repo.write_audit_log(
            action="auth.login",
            resource_type="user",
            resource_id=str(user.id),
            actor_user_id=user.id,
            ip_address=ip_address,
            request_id=request_id,
        )
        await self.repo.session.commit()

        access_token = create_access_token(
            subject=user.id,
            extra_claims={"is_super_admin": user.is_super_admin},
        )
        return TokenResponse(
            access_token=access_token,
            refresh_token=raw_refresh,
            expires_in=self.settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        )

    async def refresh(
        self,
        raw_refresh_token: str,
        *,
        user_agent: str | None = None,
        ip_address: str | None = None,
        request_id: str | None = None,
    ) -> TokenResponse:
        token_record = await self.repo.get_refresh_token_by_hash(hash_token(raw_refresh_token))
        if token_record is None:
            raise AppException(
                code="INVALID_REFRESH_TOKEN",
                message="Invalid refresh token.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        now = datetime.now(UTC)
        if token_record.revoked_at is not None:
            # Reuse detected: revoke entire token family immediately
            await self.repo.revoke_token_family(token_record.family_id)
            await self.repo.write_audit_log(
                action="auth.refresh_token_reuse_detected",
                resource_type="refresh_token",
                resource_id=str(token_record.id),
                actor_user_id=token_record.user_id,
                details={"family_id": str(token_record.family_id)},
                ip_address=ip_address,
                request_id=request_id,
            )
            await self.repo.session.commit()
            raise AppException(
                code="REFRESH_TOKEN_REUSED",
                message="Refresh token reuse detected. Session family revoked.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        if token_record.expires_at <= now:
            raise AppException(
                code="REFRESH_TOKEN_EXPIRED",
                message="Refresh token has expired.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        user = await self.repo.get_user_by_id(token_record.user_id)
        if user is None or not user.is_active:
            raise AppException(
                code="ACCOUNT_INACTIVE",
                message="User account is inactive.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        new_raw_refresh = generate_opaque_token(48)
        new_token = RefreshToken(
            user_id=user.id,
            token_hash=hash_token(new_raw_refresh),
            family_id=token_record.family_id,
            expires_at=token_record.expires_at,
            user_agent=user_agent[:512] if user_agent else None,
            ip_address=ip_address,
        )
        await self.repo.create_refresh_token(new_token)

        token_record.revoked_at = now
        token_record.replaced_by_id = new_token.id
        await self.repo.session.commit()

        access_token = create_access_token(
            subject=user.id,
            extra_claims={"is_super_admin": user.is_super_admin},
        )
        return TokenResponse(
            access_token=access_token,
            refresh_token=new_raw_refresh,
            expires_in=self.settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        )

    async def logout(
        self,
        user: User,
        payload: LogoutRequest,
        *,
        ip_address: str | None = None,
        request_id: str | None = None,
    ) -> None:
        if payload.revoke_all:
            await self.repo.revoke_all_user_tokens(user.id)
        elif payload.refresh_token:
            token_record = await self.repo.get_refresh_token_by_hash(
                hash_token(payload.refresh_token)
            )
            if token_record and token_record.user_id == user.id and token_record.revoked_at is None:
                token_record.revoked_at = datetime.now(UTC)

        await self.repo.write_audit_log(
            action="auth.logout",
            resource_type="user",
            resource_id=str(user.id),
            actor_user_id=user.id,
            details={"revoke_all": payload.revoke_all},
            ip_address=ip_address,
            request_id=request_id,
        )
        await self.repo.session.commit()

    async def verify_email(self, raw_token: str) -> None:
        record = await self.repo.get_verification_token(hash_token(raw_token), "email_verify")
        now = datetime.now(UTC)
        if record is None or record.used_at is not None or record.expires_at <= now:
            raise AppException(
                code="INVALID_VERIFICATION_TOKEN",
                message="Invalid or expired verification token.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        user = await self.repo.get_user_by_id(record.user_id)
        if user is None:
            raise AppException(
                code="USER_NOT_FOUND",
                message="User not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        user.is_verified = True
        record.used_at = now
        await self.repo.session.commit()

    async def forgot_password(self, email: str) -> str | None:
        user = await self.repo.get_user_by_email(email)
        if user is None or not user.is_active:
            return None
        raw_token = generate_opaque_token(32)
        await self.repo.create_verification_token(
            VerificationToken(
                user_id=user.id,
                token_hash=hash_token(raw_token),
                purpose="password_reset",
                expires_at=datetime.now(UTC) + timedelta(hours=1),
            )
        )
        await self.repo.session.commit()
        return raw_token if self.settings.APP_ENV != "production" else None

    async def reset_password(self, payload: ResetPasswordRequest) -> None:
        record = await self.repo.get_verification_token(hash_token(payload.token), "password_reset")
        now = datetime.now(UTC)
        if record is None or record.used_at is not None or record.expires_at <= now:
            raise AppException(
                code="INVALID_RESET_TOKEN",
                message="Invalid or expired password reset token.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        user = await self.repo.get_user_by_id(record.user_id)
        if user is None:
            raise AppException(
                code="USER_NOT_FOUND",
                message="User not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        user.password_hash = hash_password(payload.new_password)
        record.used_at = now
        await self.repo.revoke_all_user_tokens(user.id)
        await self.repo.session.commit()

    async def list_memberships(self, user_id: uuid.UUID) -> list[MembershipResponse]:
        rows = await self.repo.get_user_memberships(user_id)
        return [
            MembershipResponse(
                organization_id=org.id,
                organization_name=org.name,
                organization_slug=org.slug,
                role_name=role.name,
                is_active=member.is_active,
            )
            for member, org, role in rows
        ]

    async def list_sessions(self, user_id: uuid.UUID) -> list[SessionResponse]:
        tokens = await self.repo.list_user_sessions(user_id)
        return [SessionResponse.model_validate(t) for t in tokens]

    async def revoke_session(self, user_id: uuid.UUID, session_id: uuid.UUID) -> None:
        token = await self.repo.get_user_session_by_id(user_id, session_id)
        if token is None:
            raise AppException(
                code="SESSION_NOT_FOUND",
                message="Session not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if token.revoked_at is None:
            token.revoked_at = datetime.now(UTC)
            await self.repo.session.commit()
