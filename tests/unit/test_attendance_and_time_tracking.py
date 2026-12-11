import uuid
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.core.exceptions import AppException
from app.dependencies.tenant import TenantContext
from app.integrations.geofencing.service import (
    find_nearest_geofence,
    haversine_distance_meters,
    is_suspicious_location_jump,
)
from app.modules.attendance.models import AttendanceRecord, BreakRecord
from app.modules.attendance.schemas import (
    AttendanceCorrectionRequest,
    ClockInRequest,
    ClockOutRequest,
)
from app.modules.attendance.service import AttendanceService, recalculate_session_metrics
from app.modules.auth.models import OrganizationMember, Role, User
from app.modules.employees.models import Employee
from app.modules.organizations.models import Organization
from app.modules.time_tracking.service import TimeTrackingService, compute_period_bounds


def _make_tenant(*, tz: str = "UTC", settings: dict | None = None) -> TenantContext:
    org = Organization(
        id=uuid.uuid4(),
        name="Acme",
        slug="acme",
        timezone=tz,
        status="active",
        settings=settings or {},
    )
    user = User(
        id=uuid.uuid4(),
        email="emp@acme.com",
        password_hash="h",
        full_name="Emp",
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
        permissions=frozenset({"attendance:write", "attendance:read", "attendance:approve"}),
    )


def test_geofencing_and_suspicious_jump() -> None:
    # ~111m apart near equator
    dist = haversine_distance_meters(12.9716, 77.5946, 12.9720, 77.5946)
    assert 35.0 < dist < 55.0

    loc = SimpleNamespace(
        id=uuid.uuid4(),
        name="HQ",
        latitude=12.9716,
        longitude=77.5946,
        geofence_radius_meters=100,
        is_active=True,
    )
    inside = find_nearest_geofence(12.9720, 77.5946, [loc])
    assert inside is not None and inside.within_geofence is True

    outside = find_nearest_geofence(13.0500, 77.5946, [loc])
    assert outside is not None and outside.within_geofence is False

    t0 = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)
    # 1000 km in 5 minutes -> impossible speed -> flagged
    assert is_suspicious_location_jump(12.97, 77.59, t0, 28.61, 77.20, t0 + timedelta(minutes=5))
    # 1 km in 10 minutes -> normal
    assert not is_suspicious_location_jump(
        12.9716, 77.5946, t0, 12.9790, 77.5946, t0 + timedelta(minutes=10)
    )


def test_recalculate_session_metrics_timezone_breaks_and_overtime() -> None:
    # Org in Asia/Kolkata (UTC+5:30): 09:00 IST = 03:30 UTC, 18:00 IST = 12:30 UTC
    org = Organization(
        id=uuid.uuid4(),
        name="India Org",
        slug="india-org",
        timezone="Asia/Kolkata",
        status="active",
        settings={
            "work_start_time": "09:00",
            "work_end_time": "18:00",
            "grace_period_minutes": 15,
            "half_day_hours": 4.0,
            "break_policy": {"paid_breaks": False},
            "overtime_policy": {"enabled": True, "daily_threshold_hours": 8.0},
        },
    )
    # Clock in at 09:30 IST (04:00 UTC) -> 30 mins late (> 15 grace)
    # Clock out at 19:00 IST (13:30 UTC) -> 9h30m gross (570 mins)
    # 30m unpaid break -> 540 mins work (9h) -> 60 mins overtime
    rec = AttendanceRecord(
        id=uuid.uuid4(),
        organization_id=org.id,
        employee_id=uuid.uuid4(),
        work_date=date(2026, 12, 11),
        clock_in_at=datetime(2026, 12, 11, 4, 0, tzinfo=UTC),
        clock_out_at=datetime(2026, 12, 11, 13, 30, tzinfo=UTC),
        is_billable=True,
        breaks=[
            BreakRecord(
                id=uuid.uuid4(),
                organization_id=org.id,
                attendance_record_id=uuid.uuid4(),
                employee_id=uuid.uuid4(),
                break_start_at=datetime(2026, 12, 11, 7, 30, tzinfo=UTC),
                break_end_at=datetime(2026, 12, 11, 8, 0, tzinfo=UTC),
                duration_minutes=30,
                break_type="lunch",
            )
        ],
    )
    recalculate_session_metrics(rec, org)
    assert rec.is_late is True
    assert rec.late_minutes == 30
    assert rec.is_early_departure is False
    assert rec.total_break_minutes == 30
    assert rec.total_work_minutes == 540
    assert rec.overtime_minutes == 60
    assert rec.billable_minutes == 540
    assert rec.status == "late"

    # Paid breaks retain full 570 mins
    org.settings["break_policy"]["paid_breaks"] = True
    recalculate_session_metrics(rec, org)
    assert rec.total_work_minutes == 570
    assert rec.overtime_minutes == 90


@pytest.mark.asyncio
async def test_cannot_clock_in_twice_or_clock_out_without_session() -> None:
    tenant = _make_tenant()
    emp = Employee(
        id=uuid.uuid4(),
        organization_id=tenant.organization_id,
        user_id=tenant.user.id,
        employee_code="EMP-0001",
        full_name="Emp",
        email="emp@acme.com",
    )
    repo = MagicMock()
    repo.session = AsyncMock()
    repo.get_employee_by_user = AsyncMock(return_value=emp)
    repo.get_active_session = AsyncMock(return_value=MagicMock())

    service = AttendanceService(repo)
    with pytest.raises(AppException) as exc1:
        await service.clock_in(tenant, ClockInRequest())
    assert exc1.value.code == "ALREADY_CLOCKED_IN"
    assert exc1.value.status_code == 409

    repo.get_active_session = AsyncMock(return_value=None)
    with pytest.raises(AppException) as exc2:
        await service.clock_out(tenant, ClockOutRequest())
    assert exc2.value.code == "NOT_CLOCKED_IN"
    assert exc2.value.status_code == 400


@pytest.mark.asyncio
async def test_hr_attendance_correction_writes_audit_event() -> None:
    tenant = _make_tenant()
    rec_id = uuid.uuid4()
    emp_id = uuid.uuid4()
    rec = AttendanceRecord(
        id=rec_id,
        organization_id=tenant.organization_id,
        employee_id=emp_id,
        work_date=date(2026, 12, 11),
        clock_in_at=datetime(2026, 12, 11, 9, 0, tzinfo=UTC),
        clock_out_at=datetime(2026, 12, 11, 17, 0, tzinfo=UTC),
        status="present",
        is_billable=True,
        is_geofence_verified=False,
        suspicious_flag=False,
        breaks=[],
    )
    repo = MagicMock()
    repo.session = AsyncMock()
    repo.get_record_by_id = AsyncMock(return_value=rec)
    repo.create_event = AsyncMock()

    service = AttendanceService(repo)
    updated = await service.correct_attendance(
        tenant,
        rec_id,
        AttendanceCorrectionRequest(
            clock_out_at=datetime(2026, 12, 11, 18, 0, tzinfo=UTC),
            reason="Employee forgot to clock out before leaving",
        ),
    )
    assert updated.total_work_minutes == 540
    repo.create_event.assert_awaited_once()
    created_event = repo.create_event.call_args.args[0]
    assert created_event.event_type == "correction"
    assert created_event.reason == "Employee forgot to clock out before leaving"


@pytest.mark.asyncio
async def test_time_tracking_period_bounds_and_summary() -> None:
    start_w, end_w = compute_period_bounds("weekly", date(2026, 12, 11))
    assert start_w == date(2026, 12, 7)  # Monday
    assert end_w == date(2026, 12, 13)  # Sunday

    start_m, end_m = compute_period_bounds("monthly", date(2026, 12, 11))
    assert start_m == date(2026, 12, 1)
    assert end_m == date(2026, 12, 31)

    tenant = _make_tenant()
    emp = Employee(
        id=uuid.uuid4(),
        organization_id=tenant.organization_id,
        user_id=tenant.user.id,
        employee_code="EMP-0001",
        full_name="Emp",
        email="emp@acme.com",
    )
    att_repo = MagicMock()
    att_repo.get_employee_by_user = AsyncMock(return_value=emp)

    tt_repo = MagicMock()
    tt_repo.list_records_in_range = AsyncMock(
        return_value=[
            AttendanceRecord(
                id=uuid.uuid4(),
                organization_id=tenant.organization_id,
                employee_id=emp.id,
                work_date=date(2026, 12, 10),
                clock_in_at=datetime(2026, 12, 10, 9, 0, tzinfo=UTC),
                total_work_minutes=480,
                total_break_minutes=30,
                overtime_minutes=0,
                billable_minutes=480,
            ),
            AttendanceRecord(
                id=uuid.uuid4(),
                organization_id=tenant.organization_id,
                employee_id=emp.id,
                work_date=date(2026, 12, 11),
                clock_in_at=datetime(2026, 12, 11, 9, 0, tzinfo=UTC),
                total_work_minutes=540,
                total_break_minutes=30,
                overtime_minutes=60,
                billable_minutes=300,
            ),
        ]
    )

    service = TimeTrackingService(tt_repo, att_repo)
    summary = await service.get_summary(tenant, period="weekly", reference_date=date(2026, 12, 11))
    assert summary.total_work_minutes == 1020
    assert summary.total_break_minutes == 60
    assert summary.overtime_minutes == 60
    assert summary.billable_minutes == 780
    assert summary.non_billable_minutes == 240
    assert summary.days_worked == 2
