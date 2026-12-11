import uuid
from datetime import UTC, date, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.core.exceptions import AppException
from app.dependencies.tenant import TenantContext
from app.modules.auth.models import OrganizationMember, Role, User
from app.modules.employees.models import Employee
from app.modules.leaves.models import LeaveBalance, LeaveRequest, LeaveType
from app.modules.leaves.schemas import LeaveReviewRequest
from app.modules.leaves.service import LeaveService, calculate_leave_days
from app.modules.organizations.models import Organization
from app.modules.shifts.models import Shift
from app.modules.shifts.schemas import ShiftAssignRequest
from app.modules.shifts.service import ShiftService, compute_shift_window_utc


def _make_tenant(*, role_name: str = "MANAGER") -> TenantContext:
    org = Organization(
        id=uuid.uuid4(),
        name="Acme",
        slug="acme",
        timezone="Asia/Kolkata",
        status="active",
        settings={"working_days": [1, 2, 3, 4, 5]},
    )
    user = User(
        id=uuid.uuid4(),
        email="mgr@acme.com",
        password_hash="h",
        full_name="Manager",
        is_active=True,
        is_verified=True,
        is_super_admin=False,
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
        permissions=frozenset({"shifts:write", "shifts:read", "leaves:approve", "leaves:apply"}),
    )


def test_overnight_shift_window_utc() -> None:
    shift = Shift(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        name="Night Shift",
        start_time="22:00",
        end_time="06:00",
        is_overnight=True,
        timezone="Asia/Kolkata",
        working_days=[1, 2, 3, 4, 5],
    )
    start_utc, end_utc = compute_shift_window_utc(date(2026, 12, 11), shift, "UTC")
    # 22:00 IST = 16:30 UTC on Dec 11; 06:00 IST next day = 00:30 UTC on Dec 12
    assert start_utc == datetime(2026, 12, 11, 16, 30, tzinfo=UTC)
    assert end_utc == datetime(2026, 12, 12, 0, 30, tzinfo=UTC)
    assert (end_utc - start_utc).total_seconds() == 8 * 3600


@pytest.mark.asyncio
async def test_shift_assignment_overlap_rejected() -> None:
    tenant = _make_tenant(role_name="HR_ADMIN")
    repo = MagicMock()
    repo.get_shift = AsyncMock(return_value=MagicMock(id=uuid.uuid4()))
    repo.get_employee_by_id = AsyncMock(return_value=MagicMock(id=uuid.uuid4()))
    repo.find_overlapping_assignment = AsyncMock(return_value=MagicMock())

    service = ShiftService(repo)
    with pytest.raises(AppException) as exc:
        await service.assign_shift(
            tenant,
            ShiftAssignRequest(
                shift_id=uuid.uuid4(),
                employee_id=uuid.uuid4(),
                effective_from=date(2026, 12, 14),
            ),
        )
    assert exc.value.code == "SHIFT_ASSIGNMENT_OVERLAP"
    assert exc.value.status_code == 409


def test_calculate_leave_days_excludes_weekends_and_holidays() -> None:
    # Dec 11 (Fri) .. Dec 15 (Tue) 2026 -> Fri, Mon, Tue = 3 workdays; Dec 14 is holiday -> 2 days
    days = calculate_leave_days(
        date(2026, 12, 11),
        date(2026, 12, 15),
        is_half_day=False,
        working_days=[1, 2, 3, 4, 5],
        holiday_dates={date(2026, 12, 14)},
    )
    assert days == 2.0

    half = calculate_leave_days(
        date(2026, 12, 11),
        date(2026, 12, 11),
        is_half_day=True,
        working_days=[1, 2, 3, 4, 5],
        holiday_dates=set(),
    )
    assert half == 0.5


@pytest.mark.asyncio
async def test_manager_cannot_approve_unauthorized_leave_request() -> None:
    tenant = _make_tenant(role_name="MANAGER")
    manager_emp = Employee(
        id=uuid.uuid4(),
        organization_id=tenant.organization_id,
        user_id=tenant.user.id,
        employee_code="EMP-0001",
        full_name="Manager",
        email="mgr@acme.com",
    )
    other_manager_id = uuid.uuid4()
    target_emp = Employee(
        id=uuid.uuid4(),
        organization_id=tenant.organization_id,
        employee_code="EMP-0002",
        full_name="Other Team Emp",
        email="other@acme.com",
        manager_id=other_manager_id,
    )
    leave_req = LeaveRequest(
        id=uuid.uuid4(),
        organization_id=tenant.organization_id,
        employee_id=target_emp.id,
        leave_type_id=uuid.uuid4(),
        start_date=date(2026, 12, 14),
        end_date=date(2026, 12, 15),
        total_days=2.0,
        is_half_day=False,
        reason="Family trip",
        status="pending",
        created_at=datetime.now(UTC),
    )

    repo = MagicMock()
    repo.session = AsyncMock()
    repo.get_leave_request = AsyncMock(return_value=leave_req)
    repo.get_employee_by_user = AsyncMock(return_value=manager_emp)
    repo.get_employee_by_id = AsyncMock(return_value=target_emp)

    service = LeaveService(repo)
    with pytest.raises(AppException) as exc:
        await service.review_leave(tenant, leave_req.id, approve=True, payload=LeaveReviewRequest())
    assert exc.value.code == "UNAUTHORIZED_LEAVE_APPROVAL"
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_leave_approval_and_cancellation_updates_balance() -> None:
    tenant = _make_tenant(role_name="HR_ADMIN")
    emp = Employee(
        id=uuid.uuid4(),
        organization_id=tenant.organization_id,
        user_id=tenant.user.id,
        employee_code="EMP-0001",
        full_name="HR",
        email="hr@acme.com",
    )
    lt = LeaveType(
        id=uuid.uuid4(),
        organization_id=tenant.organization_id,
        name="Annual",
        code="ANNUAL",
        default_days_per_year=12.0,
        is_paid=True,
        requires_approval=True,
        allow_half_day=True,
    )
    balance = LeaveBalance(
        id=uuid.uuid4(),
        organization_id=tenant.organization_id,
        employee_id=emp.id,
        leave_type_id=lt.id,
        year=2026,
        allocated_days=12.0,
        used_days=0.0,
        pending_days=2.0,
        carried_forward_days=0.0,
    )
    leave_req = LeaveRequest(
        id=uuid.uuid4(),
        organization_id=tenant.organization_id,
        employee_id=emp.id,
        leave_type_id=lt.id,
        start_date=date(2026, 12, 14),
        end_date=date(2026, 12, 15),
        total_days=2.0,
        is_half_day=False,
        reason="Vacation",
        status="pending",
        created_at=datetime.now(UTC),
    )

    repo = MagicMock()
    repo.session = AsyncMock()
    repo.get_leave_request = AsyncMock(return_value=leave_req)
    repo.get_balance = AsyncMock(return_value=balance)
    repo.get_employee_by_user = AsyncMock(return_value=emp)

    service = LeaveService(repo)
    approved = await service.review_leave(
        tenant, leave_req.id, approve=True, payload=LeaveReviewRequest(comment="Enjoy!")
    )
    assert approved.status == "approved"
    assert balance.pending_days == 0.0
    assert balance.used_days == 2.0
    assert balance.available_days == 10.0

    cancelled = await service.cancel_leave(tenant, leave_req.id)
    assert cancelled.status == "cancelled"
    assert balance.used_days == 0.0
    assert balance.available_days == 12.0
