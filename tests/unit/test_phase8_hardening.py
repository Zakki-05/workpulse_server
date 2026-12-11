import uuid
from datetime import date
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.core.exceptions import AppException
from app.dependencies.tenant import TenantContext
from app.integrations.facial_verification.service import verify_facial_identity
from app.middleware.rate_limit import SlidingWindowRateLimiter
from app.modules.auth.models import OrganizationMember, Role, User
from app.modules.organizations.entitlements import (
    assert_employee_seat_available,
    get_plan_entitlements,
)
from app.modules.organizations.models import Organization
from app.modules.reports.schemas import WorkHoursReportRow
from app.modules.reports.service import ReportsService


def test_saas_plan_entitlements_and_seat_limits() -> None:
    free = get_plan_entitlements("free")
    assert free.max_employees == 10
    assert free.facial_verification_enabled is False

    pro = get_plan_entitlements("professional")
    assert pro.max_employees == 250
    assert pro.facial_verification_enabled is True
    assert pro.advanced_analytics_enabled is True

    assert_employee_seat_available(9, free.max_employees)
    with pytest.raises(AppException) as exc:
        assert_employee_seat_available(10, free.max_employees)
    assert exc.value.code == "PLAN_SEAT_LIMIT_REACHED"
    assert exc.value.status_code == 403


def test_facial_verification_requires_consent_and_liveness() -> None:
    vec = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8]

    with pytest.raises(AppException) as exc1:
        verify_facial_identity(
            has_explicit_consent=False, liveness_score=0.95, embedding_vector=vec
        )
    assert exc1.value.code == "BIOMETRIC_CONSENT_REQUIRED"

    with pytest.raises(AppException) as exc2:
        verify_facial_identity(
            has_explicit_consent=True, liveness_score=0.40, embedding_vector=vec
        )
    assert exc2.value.code == "ANTI_SPOOFING_CHECK_FAILED"

    enrolled = verify_facial_identity(
        has_explicit_consent=True, liveness_score=0.96, embedding_vector=vec
    )
    assert enrolled.verified is True
    matched = verify_facial_identity(
        has_explicit_consent=True,
        liveness_score=0.94,
        embedding_vector=vec,
        stored_digest=enrolled.embedding_digest,
    )
    assert matched.verified is True


def test_sliding_window_rate_limiter() -> None:
    limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=60)
    assert limiter.check("127.0.0.1:/api/v1/auth/login", now=100.0) == (True, 0)
    assert limiter.check("127.0.0.1:/api/v1/auth/login", now=101.0) == (True, 0)
    allowed, retry_after = limiter.check("127.0.0.1:/api/v1/auth/login", now=102.0)
    assert allowed is False
    assert retry_after >= 50
    # After window expires, requests are allowed again
    assert limiter.check("127.0.0.1:/api/v1/auth/login", now=161.0) == (True, 0)


@pytest.mark.asyncio
async def test_intelligent_analytics_detects_overtime_anomalies() -> None:
    org = Organization(
        id=uuid.uuid4(),
        name="Acme",
        slug="acme",
        timezone="UTC",
        status="active",
        settings={},
    )
    user = User(
        id=uuid.uuid4(),
        email="hr@acme.com",
        password_hash="h",
        full_name="HR",
        is_active=True,
        is_verified=True,
        is_super_admin=False,
    )
    role = Role(id=uuid.uuid4(), name="HR_ADMIN", is_system=True)
    member = OrganizationMember(
        id=uuid.uuid4(),
        organization_id=org.id,
        user_id=user.id,
        role_id=role.id,
        is_active=True,
    )
    tenant = TenantContext(
        user=user,
        organization=org,
        member=member,
        role=role,
        permissions=frozenset({"reports:read"}),
    )

    repo = MagicMock()
    repo.count_active_employees = AsyncMock(return_value=3)
    service = ReportsService(repo)
    service.get_work_hours_report = AsyncMock(
        return_value=[
            WorkHoursReportRow(
                employee_id=uuid.uuid4(),
                employee_code="EMP-0001",
                full_name="Normal Worker 1",
                days_worked=20,
                total_work_hours=160.0,
                total_break_hours=10.0,
                total_overtime_hours=2.0,
                billable_hours=160.0,
            ),
            WorkHoursReportRow(
                employee_id=uuid.uuid4(),
                employee_code="EMP-0003",
                full_name="Normal Worker 2",
                days_worked=20,
                total_work_hours=160.0,
                total_break_hours=10.0,
                total_overtime_hours=2.0,
                billable_hours=160.0,
            ),
            WorkHoursReportRow(
                employee_id=uuid.uuid4(),
                employee_code="EMP-0002",
                full_name="Overtime Outlier",
                days_worked=20,
                total_work_hours=190.0,
                total_break_hours=10.0,
                total_overtime_hours=30.0,
                billable_hours=190.0,
            ),
        ]
    )

    res = await service.get_intelligent_analytics(tenant, days=30)
    assert res.workforce_utilization_pct > 0
    assert len(res.overtime_anomalies) == 1
    assert res.overtime_anomalies[0].employee_code == "EMP-0002"
    assert date.today() is not None
