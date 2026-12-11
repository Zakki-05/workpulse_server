import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import ValidationError

from app.core.exceptions import AppException
from app.modules.employees.models import Employee
from app.modules.employees.schemas import EmployeeCreateRequest, EmployeeUpdateRequest
from app.modules.employees.service import EmployeeService
from app.modules.organizations.models import Organization
from app.modules.organizations.schemas import (
    OrganizationSettingsSchema,
    OrganizationUpdateRequest,
)
from app.modules.organizations.service import OrganizationService


def test_organization_timezone_and_working_days_validation() -> None:
    req = OrganizationUpdateRequest(name="Acme Corp", timezone="Asia/Kolkata")
    assert req.timezone == "Asia/Kolkata"

    with pytest.raises(ValidationError):
        OrganizationUpdateRequest(timezone="Invalid/Zone")

    settings = OrganizationSettingsSchema(working_days=[5, 1, 3, 1])
    assert settings.working_days == [1, 3, 5]

    with pytest.raises(ValidationError):
        OrganizationSettingsSchema(working_days=[])


@pytest.mark.asyncio
async def test_organization_service_updates_settings() -> None:
    repo = MagicMock()
    repo.session = AsyncMock()
    now = datetime.now(UTC)
    org = Organization(
        id=uuid.uuid4(),
        name="Acme",
        slug="acme",
        timezone="UTC",
        status="active",
        settings={},
        created_at=now,
        updated_at=now,
    )
    service = OrganizationService(repo)
    payload = OrganizationSettingsSchema(grace_period_minutes=10, geofence_required=True)

    res = await service.update_settings(org, payload)
    assert res.settings["grace_period_minutes"] == 10
    assert res.settings["geofence_required"] is True
    repo.session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_employee_create_auto_code_and_self_manager_guard() -> None:
    org_id = uuid.uuid4()
    emp_id = uuid.uuid4()
    now = datetime.now(UTC)

    repo = MagicMock()
    repo.session = AsyncMock()
    repo.get_employee_by_email = AsyncMock(return_value=None)
    repo.count_employees_for_org = AsyncMock(return_value=0)

    async def _create_emp(emp: Employee) -> Employee:
        emp.id = emp_id
        emp.created_at = now
        emp.updated_at = now
        return emp

    repo.create_employee = AsyncMock(side_effect=_create_emp)
    service = EmployeeService(repo)

    created = await service.create_employee(
        org_id,
        EmployeeCreateRequest(full_name="Jane Doe", email="jane@acme.com"),
    )
    assert created.employee_code == "EMP-0001"
    assert created.email == "jane@acme.com"

    # Self-manager update must fail
    existing = Employee(
        id=emp_id,
        organization_id=org_id,
        employee_code="EMP-0001",
        full_name="Jane Doe",
        email="jane@acme.com",
        employment_status="active",
        created_at=now,
        updated_at=now,
    )
    repo.get_employee = AsyncMock(return_value=existing)
    with pytest.raises(AppException) as exc:
        await service.update_employee(org_id, emp_id, EmployeeUpdateRequest(manager_id=emp_id))
    assert exc.value.code == "INVALID_MANAGER"
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_employee_bulk_csv_import() -> None:
    org_id = uuid.uuid4()
    repo = MagicMock()
    repo.session = AsyncMock()
    repo.count_employees_for_org = AsyncMock(return_value=2)

    async def _by_email(_org: uuid.UUID, email: str) -> Employee | None:
        if email == "dup@acme.com":
            return MagicMock()
        return None

    repo.get_employee_by_email = AsyncMock(side_effect=_by_email)
    repo.create_employee = AsyncMock()

    csv_data = (
        "full_name,email,designation,joining_date\n"
        "Alice Smith,alice@acme.com,Engineer,2026-01-15\n"
        "Duplicate User,dup@acme.com,Manager,2026-02-01\n"
        "Bad Date,bad@acme.com,Analyst,not-a-date\n"
    )
    service = EmployeeService(repo)
    result = await service.bulk_import_csv(org_id, csv_data)

    assert result.created_count == 1
    assert result.skipped_count == 2
    assert len(result.errors) == 2
    repo.create_employee.assert_awaited_once()
