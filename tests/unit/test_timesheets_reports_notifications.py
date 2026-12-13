import uuid
from datetime import UTC, date, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.core.exceptions import AppException
from app.dependencies.tenant import TenantContext
from app.integrations.exports.service import (
    export_csv_bytes,
    export_excel_bytes,
    export_pdf_bytes,
)
from app.modules.attendance.models import AttendanceRecord
from app.modules.auth.models import OrganizationMember, Role, User
from app.modules.employees.models import Employee
from app.modules.notifications.models import Notification
from app.modules.notifications.service import NotificationService
from app.modules.organizations.models import Organization
from app.modules.timesheets.models import Timesheet
from app.modules.timesheets.schemas import TimesheetGenerateRequest, TimesheetRejectRequest
from app.modules.timesheets.service import TimesheetService


def _make_tenant() -> TenantContext:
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
        full_name="HR Admin",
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
    return TenantContext(
        user=user,
        organization=org,
        member=member,
        role=role,
        permissions=frozenset(
            {"timesheets:submit", "timesheets:approve", "timesheets:read", "notifications:read"}
        ),
    )


def test_export_csv_excel_and_pdf() -> None:
    headers = ["Date", "Hours", "Status"]
    rows = [["2026-12-11", "8.5", "present"]]

    csv_bytes = export_csv_bytes(headers, rows)
    assert b"Date,Hours,Status" in csv_bytes
    assert b"2026-12-11,8.5,present" in csv_bytes

    xlsx_bytes = export_excel_bytes("Report", headers, rows)
    assert xlsx_bytes[:2] == b"PK"

    pdf_bytes = export_pdf_bytes("Report Title", headers, rows)
    assert pdf_bytes[:4] == b"%PDF"


@pytest.mark.asyncio
async def test_timesheet_generation_totals_and_workflow() -> None:
    tenant = _make_tenant()
    emp = Employee(
        id=uuid.uuid4(),
        organization_id=tenant.organization_id,
        user_id=tenant.user.id,
        employee_code="EMP-0001",
        full_name="HR",
        email="hr@acme.com",
    )
    att1 = AttendanceRecord(
        id=uuid.uuid4(),
        organization_id=tenant.organization_id,
        employee_id=emp.id,
        work_date=date(2026, 12, 10),
        clock_in_at=datetime(2026, 12, 10, 9, 0, tzinfo=UTC),
        clock_out_at=datetime(2026, 12, 10, 18, 0, tzinfo=UTC),
        total_work_minutes=510,
        overtime_minutes=30,
        total_break_minutes=30,
        billable_minutes=510,
    )
    att2 = AttendanceRecord(
        id=uuid.uuid4(),
        organization_id=tenant.organization_id,
        employee_id=emp.id,
        work_date=date(2026, 12, 11),
        clock_in_at=datetime(2026, 12, 11, 9, 0, tzinfo=UTC),
        clock_out_at=datetime(2026, 12, 11, 17, 30, tzinfo=UTC),
        total_work_minutes=480,
        overtime_minutes=0,
        total_break_minutes=30,
        billable_minutes=480,
    )

    repo = MagicMock()
    repo.session = AsyncMock()
    repo.get_employee_by_user = AsyncMock(return_value=emp)
    repo.get_by_period = AsyncMock(return_value=None)
    repo.get_completed_attendance_in_range = AsyncMock(return_value=[att1, att2])

    created_holder: list[Timesheet] = []

    async def _create_ts(ts: Timesheet) -> Timesheet:
        ts.id = uuid.uuid4()
        for e in ts.entries:
            e.id = uuid.uuid4()
        created_holder.append(ts)
        return ts

    async def _get_by_id(_org: uuid.UUID, _id: uuid.UUID) -> Timesheet | None:
        ts = created_holder[0]
        for e in ts.entries:
            if e.id is None:
                e.id = uuid.uuid4()
        return ts

    repo.create_timesheet = AsyncMock(side_effect=_create_ts)
    repo.get_by_id = AsyncMock(side_effect=_get_by_id)

    service = TimesheetService(repo)
    ts_res = await service.generate(
        tenant, TimesheetGenerateRequest(period_type="weekly", reference_date=date(2026, 12, 11))
    )
    assert ts_res.total_regular_minutes == 960
    assert ts_res.total_overtime_minutes == 30
    assert ts_res.total_break_minutes == 60
    assert ts_res.total_billable_minutes == 990
    assert ts_res.status == "draft"

    submitted = await service.submit(tenant, ts_res.id)
    assert submitted.status == "submitted"

    rejected = await service.reject(
        tenant, ts_res.id, TimesheetRejectRequest(comment="Missing break log")
    )
    assert rejected.status == "rejected"

    resubmitted = await service.submit(tenant, ts_res.id)
    assert resubmitted.status == "submitted"

    # Approval must be performed by a different employee (self-approval is blocked)
    approver_emp = Employee(
        id=uuid.uuid4(),
        organization_id=tenant.organization_id,
        user_id=uuid.uuid4(),
        employee_code="EMP-0002",
        full_name="Reviewer",
        email="reviewer@acme.com",
    )
    repo.get_employee_by_user = AsyncMock(return_value=approver_emp)
    approved = await service.approve(tenant, ts_res.id)
    assert approved.status == "approved"

    locked = await service.lock(tenant, ts_res.id)
    assert locked.status == "locked"

    # Locked timesheet cannot be regenerated
    repo.get_by_period = AsyncMock(return_value=created_holder[0])
    with pytest.raises(AppException) as exc:
        await service.generate(
            tenant,
            TimesheetGenerateRequest(period_type="weekly", reference_date=date(2026, 12, 11)),
        )
    assert exc.value.code == "TIMESHEET_LOCKED"
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_notification_mark_read() -> None:
    tenant = _make_tenant()
    notif = Notification(
        id=uuid.uuid4(),
        organization_id=tenant.organization_id,
        user_id=tenant.user.id,
        category="leave",
        title="Leave Approved",
        message="Your leave request was approved.",
        is_read=False,
        payload={},
        created_at=datetime.now(UTC),
    )
    repo = MagicMock()
    repo.session = AsyncMock()
    repo.get_by_id = AsyncMock(return_value=notif)

    service = NotificationService(repo)
    res = await service.mark_read(tenant, notif.id)
    assert res.is_read is True
    assert res.read_at is not None
