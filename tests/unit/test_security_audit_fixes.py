import uuid
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.exceptions import AppException
from app.dependencies.tenant import TenantContext
from app.modules.attendance.schemas import AttendanceCorrectionRequest
from app.modules.attendance.service import AttendanceService
from app.modules.notifications.ws import ConnectionManager
from app.modules.shifts.schemas import ShiftChangeReviewRequest
from app.modules.shifts.service import ShiftService
from app.modules.timesheets.service import TimesheetService


def _make_tenant(
    *,
    role_name: str = "EMPLOYEE",
    permissions: set[str] | None = None,
    is_super_admin: bool = False,
    org_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
) -> TenantContext:
    oid = org_id or uuid.uuid4()
    uid = user_id or uuid.uuid4()
    user = SimpleNamespace(id=uid, is_super_admin=is_super_admin, is_active=True)
    org = SimpleNamespace(id=oid, timezone="UTC", settings={})
    member = SimpleNamespace(id=uuid.uuid4(), user_id=uid, organization_id=oid, is_active=True)
    role = SimpleNamespace(id=uuid.uuid4(), name=role_name)
    return TenantContext(
        user=user,
        organization=org,
        member=member,
        role=role,
        permissions=frozenset(permissions or {"organizations:read", "timesheets:submit"}),
    )


def test_production_rejects_default_or_short_secret_key() -> None:
    with pytest.raises(ValidationError):
        Settings(APP_ENV="production", SECRET_KEY="dev-only-insecure-secret-key-change-me")

    with pytest.raises(ValidationError):
        Settings(APP_ENV="production", SECRET_KEY="too-short")

    ok = Settings(APP_ENV="production", SECRET_KEY="a" * 32)
    assert ok.APP_ENV == "production"


@pytest.mark.asyncio
async def test_timesheet_idor_blocked_for_other_employee() -> None:
    org_id = uuid.uuid4()
    caller_emp = SimpleNamespace(id=uuid.uuid4())
    other_emp_id = uuid.uuid4()
    ts = SimpleNamespace(
        id=uuid.uuid4(),
        organization_id=org_id,
        employee_id=other_emp_id,
        status="draft",
        entries=[],
    )

    repo = MagicMock()
    repo.get_by_id = AsyncMock(return_value=ts)
    repo.get_employee_by_user = AsyncMock(return_value=caller_emp)
    repo.session = MagicMock(commit=AsyncMock())

    service = TimesheetService(repo)
    tenant = _make_tenant(role_name="EMPLOYEE", org_id=org_id)

    with pytest.raises(AppException) as exc_view:
        await service.get_timesheet(tenant, ts.id)
    assert exc_view.value.status_code == 403

    with pytest.raises(AppException) as exc_submit:
        await service.submit(tenant, ts.id)
    assert exc_submit.value.status_code == 403

    with pytest.raises(AppException) as exc_export:
        await service.export(tenant, ts.id, "pdf")
    assert exc_export.value.status_code == 403


@pytest.mark.asyncio
async def test_timesheet_self_approval_blocked_for_manager() -> None:
    org_id = uuid.uuid4()
    emp_id = uuid.uuid4()
    ts = SimpleNamespace(
        id=uuid.uuid4(),
        organization_id=org_id,
        employee_id=emp_id,
        status="submitted",
    )

    repo = MagicMock()
    repo.get_by_id = AsyncMock(return_value=ts)
    repo.get_employee_by_user = AsyncMock(return_value=SimpleNamespace(id=emp_id))
    repo.session = MagicMock(commit=AsyncMock())

    service = TimesheetService(repo)
    tenant = _make_tenant(
        role_name="MANAGER",
        permissions={"organizations:read", "timesheets:read", "timesheets:approve"},
        org_id=org_id,
    )

    with pytest.raises(AppException) as exc:
        await service.approve(tenant, ts.id)
    assert exc.value.code == "SELF_APPROVAL_FORBIDDEN"
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_attendance_correction_rejects_clock_in_after_existing_clock_out() -> None:
    org_id = uuid.uuid4()
    now = datetime.now(UTC)
    record = SimpleNamespace(
        id=uuid.uuid4(),
        organization_id=org_id,
        employee_id=uuid.uuid4(),
        work_date=now.date(),
        clock_in_at=now - timedelta(hours=8),
        clock_out_at=now - timedelta(hours=1),
        status="present",
        is_billable=True,
        breaks=[],
    )

    repo = MagicMock()
    repo.get_record_by_id = AsyncMock(return_value=record)
    repo.session = MagicMock(commit=AsyncMock())

    service = AttendanceService(repo)
    tenant = _make_tenant(role_name="HR_ADMIN", permissions={"attendance:approve"}, org_id=org_id)

    payload = AttendanceCorrectionRequest(
        clock_in_at=now,
        reason="Correction pushing clock-in past clock-out",
    )
    with pytest.raises(AppException) as exc:
        await service.correct_attendance(tenant, record.id, payload)
    assert exc.value.code == "INVALID_TIME_RANGE"
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_shift_change_approval_creates_override_assignment() -> None:
    org_id = uuid.uuid4()
    req_date = date(2026, 12, 15)
    emp_id = uuid.uuid4()
    shift_id = uuid.uuid4()
    now = datetime.now(UTC)

    change_req = SimpleNamespace(
        id=uuid.uuid4(),
        organization_id=org_id,
        employee_id=emp_id,
        current_shift_id=None,
        requested_shift_id=shift_id,
        requested_date=req_date,
        reason="Doctor appointment",
        status="pending",
        reviewed_by_id=None,
        reviewed_at=None,
        review_comment=None,
        created_at=now,
    )

    repo = MagicMock()
    repo.get_change_request = AsyncMock(return_value=change_req)
    repo.find_overlapping_assignment = AsyncMock(return_value=None)
    repo.create_assignment = AsyncMock()
    repo.session = MagicMock(commit=AsyncMock(), refresh=AsyncMock())

    service = ShiftService(repo)
    tenant = _make_tenant(role_name="MANAGER", permissions={"shifts:write"}, org_id=org_id)

    result = await service.review_shift_change(
        tenant, change_req.id, approve=True, payload=ShiftChangeReviewRequest(comment="Approved")
    )
    assert result.status == "approved"
    repo.create_assignment.assert_awaited_once()
    created_assignment = repo.create_assignment.call_args.args[0]
    assert created_assignment.shift_id == shift_id
    assert created_assignment.effective_from == req_date
    assert created_assignment.effective_to == req_date
    assert created_assignment.is_recurring is False


@pytest.mark.asyncio
async def test_ws_connection_manager_cleans_up_empty_keys() -> None:
    manager = ConnectionManager()
    ws = AsyncMock()
    await manager.connect("user-1", ws)
    assert "user-1" in manager._connections
    manager.disconnect("user-1", ws)
    assert "user-1" not in manager._connections
