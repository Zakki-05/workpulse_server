import csv
import io
import uuid
from datetime import UTC, date, datetime

from fastapi import status

from app.core.exceptions import AppException
from app.core.pagination import PaginatedResponse, PaginationParams
from app.modules.employees.models import Department, Employee, OfficeLocation, Team
from app.modules.employees.repository import EmployeeRepository
from app.modules.employees.schemas import (
    BulkImportResultResponse,
    DepartmentCreateRequest,
    DepartmentResponse,
    DepartmentUpdateRequest,
    EmployeeCreateRequest,
    EmployeeResponse,
    EmployeeUpdateRequest,
    OfficeLocationCreateRequest,
    OfficeLocationResponse,
    OfficeLocationUpdateRequest,
    TeamCreateRequest,
    TeamResponse,
    TeamUpdateRequest,
)


class EmployeeService:
    """Business logic for departments, teams, office locations, and employees."""

    def __init__(self, repo: EmployeeRepository) -> None:
        self.repo = repo

    # --- Departments ---
    async def list_departments(self, org_id: uuid.UUID) -> list[DepartmentResponse]:
        items = await self.repo.list_departments(org_id)
        return [DepartmentResponse.model_validate(d) for d in items]

    async def create_department(
        self, org_id: uuid.UUID, payload: DepartmentCreateRequest
    ) -> DepartmentResponse:
        dept = Department(
            organization_id=org_id,
            name=payload.name.strip(),
            code=payload.code.strip().upper() if payload.code else None,
            description=payload.description,
        )
        await self.repo.create_department(dept)
        await self.repo.session.commit()
        await self.repo.session.refresh(dept)
        return DepartmentResponse.model_validate(dept)

    async def update_department(
        self, org_id: uuid.UUID, dept_id: uuid.UUID, payload: DepartmentUpdateRequest
    ) -> DepartmentResponse:
        dept = await self.repo.get_department(org_id, dept_id)
        if dept is None:
            raise AppException(
                code="DEPARTMENT_NOT_FOUND",
                message="Department not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if payload.name is not None:
            dept.name = payload.name.strip()
        if payload.code is not None:
            dept.code = payload.code.strip().upper()
        if payload.description is not None:
            dept.description = payload.description
        await self.repo.session.commit()
        await self.repo.session.refresh(dept)
        return DepartmentResponse.model_validate(dept)

    async def delete_department(self, org_id: uuid.UUID, dept_id: uuid.UUID) -> None:
        dept = await self.repo.get_department(org_id, dept_id)
        if dept is None:
            raise AppException(
                code="DEPARTMENT_NOT_FOUND",
                message="Department not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        dept.deleted_at = datetime.now(UTC)
        await self.repo.session.commit()

    # --- Teams ---
    async def list_teams(
        self, org_id: uuid.UUID, *, department_id: uuid.UUID | None = None
    ) -> list[TeamResponse]:
        items = await self.repo.list_teams(org_id, department_id=department_id)
        return [TeamResponse.model_validate(t) for t in items]

    async def create_team(self, org_id: uuid.UUID, payload: TeamCreateRequest) -> TeamResponse:
        if payload.department_id is not None:
            dept = await self.repo.get_department(org_id, payload.department_id)
            if dept is None:
                raise AppException(
                    code="DEPARTMENT_NOT_FOUND",
                    message="Department not found in this organization.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
        team = Team(
            organization_id=org_id,
            department_id=payload.department_id,
            name=payload.name.strip(),
            description=payload.description,
        )
        await self.repo.create_team(team)
        await self.repo.session.commit()
        await self.repo.session.refresh(team)
        return TeamResponse.model_validate(team)

    async def update_team(
        self, org_id: uuid.UUID, team_id: uuid.UUID, payload: TeamUpdateRequest
    ) -> TeamResponse:
        team = await self.repo.get_team(org_id, team_id)
        if team is None:
            raise AppException(
                code="TEAM_NOT_FOUND",
                message="Team not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if payload.department_id is not None:
            if await self.repo.get_department(org_id, payload.department_id) is None:
                raise AppException(
                    code="DEPARTMENT_NOT_FOUND",
                    message="Department not found in this organization.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            team.department_id = payload.department_id
        if payload.name is not None:
            team.name = payload.name.strip()
        if payload.description is not None:
            team.description = payload.description
        await self.repo.session.commit()
        await self.repo.session.refresh(team)
        return TeamResponse.model_validate(team)

    async def delete_team(self, org_id: uuid.UUID, team_id: uuid.UUID) -> None:
        team = await self.repo.get_team(org_id, team_id)
        if team is None:
            raise AppException(
                code="TEAM_NOT_FOUND",
                message="Team not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        team.deleted_at = datetime.now(UTC)
        await self.repo.session.commit()

    # --- Office Locations ---
    async def list_locations(self, org_id: uuid.UUID) -> list[OfficeLocationResponse]:
        items = await self.repo.list_locations(org_id)
        return [OfficeLocationResponse.model_validate(loc) for loc in items]

    async def create_location(
        self, org_id: uuid.UUID, payload: OfficeLocationCreateRequest
    ) -> OfficeLocationResponse:
        loc = OfficeLocation(
            organization_id=org_id,
            name=payload.name.strip(),
            address=payload.address,
            latitude=payload.latitude,
            longitude=payload.longitude,
            geofence_radius_meters=payload.geofence_radius_meters,
            is_active=payload.is_active,
        )
        await self.repo.create_location(loc)
        await self.repo.session.commit()
        await self.repo.session.refresh(loc)
        return OfficeLocationResponse.model_validate(loc)

    async def update_location(
        self, org_id: uuid.UUID, location_id: uuid.UUID, payload: OfficeLocationUpdateRequest
    ) -> OfficeLocationResponse:
        loc = await self.repo.get_location(org_id, location_id)
        if loc is None:
            raise AppException(
                code="LOCATION_NOT_FOUND",
                message="Office location not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        for field in (
            "name",
            "address",
            "latitude",
            "longitude",
            "geofence_radius_meters",
            "is_active",
        ):
            val = getattr(payload, field)
            if val is not None:
                setattr(loc, field, val.strip() if isinstance(val, str) else val)
        await self.repo.session.commit()
        await self.repo.session.refresh(loc)
        return OfficeLocationResponse.model_validate(loc)

    async def delete_location(self, org_id: uuid.UUID, location_id: uuid.UUID) -> None:
        loc = await self.repo.get_location(org_id, location_id)
        if loc is None:
            raise AppException(
                code="LOCATION_NOT_FOUND",
                message="Office location not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        loc.deleted_at = datetime.now(UTC)
        await self.repo.session.commit()

    # --- Employees ---
    async def _validate_employee_relations(
        self,
        org_id: uuid.UUID,
        *,
        department_id: uuid.UUID | None,
        team_id: uuid.UUID | None,
        manager_id: uuid.UUID | None,
        default_location_id: uuid.UUID | None,
        self_employee_id: uuid.UUID | None = None,
    ) -> None:
        if (
            department_id is not None
            and await self.repo.get_department(org_id, department_id) is None
        ):
            raise AppException(
                code="DEPARTMENT_NOT_FOUND",
                message="Department not found in this organization.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if team_id is not None and await self.repo.get_team(org_id, team_id) is None:
            raise AppException(
                code="TEAM_NOT_FOUND",
                message="Team not found in this organization.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if manager_id is not None:
            if self_employee_id is not None and manager_id == self_employee_id:
                raise AppException(
                    code="INVALID_MANAGER",
                    message="An employee cannot be their own manager.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            if await self.repo.get_employee(org_id, manager_id) is None:
                raise AppException(
                    code="MANAGER_NOT_FOUND",
                    message="Manager not found in this organization.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
        if (
            default_location_id is not None
            and await self.repo.get_location(org_id, default_location_id) is None
        ):
            raise AppException(
                code="LOCATION_NOT_FOUND",
                message="Office location not found in this organization.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

    async def generate_employee_code(self, org_id: uuid.UUID) -> str:
        count = await self.repo.count_employees_for_org(org_id)
        return f"EMP-{count + 1:04d}"

    async def list_employees(
        self,
        org_id: uuid.UUID,
        pagination: PaginationParams,
        *,
        search: str | None = None,
        department_id: uuid.UUID | None = None,
        team_id: uuid.UUID | None = None,
        employment_status: str | None = None,
        manager_id: uuid.UUID | None = None,
    ) -> PaginatedResponse[EmployeeResponse]:
        items, total = await self.repo.list_employees(
            org_id,
            search=search,
            department_id=department_id,
            team_id=team_id,
            employment_status=employment_status,
            manager_id=manager_id,
            offset=pagination.offset,
            limit=pagination.page_size,
        )
        return PaginatedResponse.build(
            items=[EmployeeResponse.model_validate(e) for e in items],
            total=total,
            page=pagination.page,
            page_size=pagination.page_size,
        )

    async def get_employee(self, org_id: uuid.UUID, employee_id: uuid.UUID) -> EmployeeResponse:
        emp = await self.repo.get_employee(org_id, employee_id)
        if emp is None:
            raise AppException(
                code="EMPLOYEE_NOT_FOUND",
                message="Employee not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        return EmployeeResponse.model_validate(emp)

    async def get_my_employee_profile(
        self, org_id: uuid.UUID, user_id: uuid.UUID
    ) -> EmployeeResponse:
        emp = await self.repo.get_employee_by_user(org_id, user_id)
        if emp is None:
            raise AppException(
                code="EMPLOYEE_PROFILE_NOT_FOUND",
                message="No employee profile linked to your account in this organization.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        return EmployeeResponse.model_validate(emp)

    async def create_employee(
        self, org_id: uuid.UUID, payload: EmployeeCreateRequest
    ) -> EmployeeResponse:
        if await self.repo.get_employee_by_email(org_id, payload.email) is not None:
            raise AppException(
                code="EMPLOYEE_EMAIL_EXISTS",
                message="An employee with this email already exists in the organization.",
                status_code=status.HTTP_409_CONFLICT,
            )

        await self._validate_employee_relations(
            org_id,
            department_id=payload.department_id,
            team_id=payload.team_id,
            manager_id=payload.manager_id,
            default_location_id=payload.default_location_id,
        )

        code = (
            payload.employee_code.strip().upper()
            if payload.employee_code
            else await self.generate_employee_code(org_id)
        )
        emp = Employee(
            organization_id=org_id,
            user_id=payload.user_id,
            employee_code=code,
            full_name=payload.full_name.strip(),
            email=payload.email.lower(),
            phone=payload.phone,
            designation=payload.designation,
            department_id=payload.department_id,
            team_id=payload.team_id,
            manager_id=payload.manager_id,
            default_location_id=payload.default_location_id,
            employment_status=payload.employment_status,
            joining_date=payload.joining_date,
            profile_picture_url=payload.profile_picture_url,
        )
        await self.repo.create_employee(emp)
        await self.repo.session.commit()
        await self.repo.session.refresh(emp)
        return EmployeeResponse.model_validate(emp)

    async def update_employee(
        self, org_id: uuid.UUID, employee_id: uuid.UUID, payload: EmployeeUpdateRequest
    ) -> EmployeeResponse:
        emp = await self.repo.get_employee(org_id, employee_id)
        if emp is None:
            raise AppException(
                code="EMPLOYEE_NOT_FOUND",
                message="Employee not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        await self._validate_employee_relations(
            org_id,
            department_id=payload.department_id,
            team_id=payload.team_id,
            manager_id=payload.manager_id,
            default_location_id=payload.default_location_id,
            self_employee_id=emp.id,
        )

        for field in (
            "full_name",
            "phone",
            "designation",
            "department_id",
            "team_id",
            "manager_id",
            "default_location_id",
            "employment_status",
            "joining_date",
            "profile_picture_url",
        ):
            val = getattr(payload, field)
            if val is not None:
                setattr(emp, field, val.strip() if isinstance(val, str) else val)

        await self.repo.session.commit()
        await self.repo.session.refresh(emp)
        return EmployeeResponse.model_validate(emp)

    async def delete_employee(self, org_id: uuid.UUID, employee_id: uuid.UUID) -> None:
        emp = await self.repo.get_employee(org_id, employee_id)
        if emp is None:
            raise AppException(
                code="EMPLOYEE_NOT_FOUND",
                message="Employee not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        emp.employment_status = "inactive"
        emp.deleted_at = datetime.now(UTC)
        await self.repo.session.commit()

    async def bulk_import_csv(self, org_id: uuid.UUID, csv_text: str) -> BulkImportResultResponse:
        reader = csv.DictReader(io.StringIO(csv_text))
        created = 0
        skipped = 0
        errors: list[str] = []

        if (
            not reader.fieldnames
            or "full_name" not in reader.fieldnames
            or "email" not in reader.fieldnames
        ):
            raise AppException(
                code="INVALID_CSV_HEADERS",
                message="CSV must include at least 'full_name' and 'email' columns.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        base_count = await self.repo.count_employees_for_org(org_id)
        for idx, row in enumerate(reader, start=2):
            full_name = (row.get("full_name") or "").strip()
            email = (row.get("email") or "").strip().lower()
            if not full_name or not email or "@" not in email:
                skipped += 1
                errors.append(f"Row {idx}: invalid full_name or email.")
                continue

            if await self.repo.get_employee_by_email(org_id, email) is not None:
                skipped += 1
                errors.append(f"Row {idx}: email '{email}' already exists.")
                continue

            joining_date_val: date | None = None
            raw_date = (row.get("joining_date") or "").strip()
            if raw_date:
                try:
                    joining_date_val = date.fromisoformat(raw_date)
                except ValueError:
                    skipped += 1
                    errors.append(f"Row {idx}: invalid joining_date '{raw_date}' (use YYYY-MM-DD).")
                    continue

            base_count += 1
            emp = Employee(
                organization_id=org_id,
                employee_code=f"EMP-{base_count:04d}",
                full_name=full_name,
                email=email,
                phone=(row.get("phone") or "").strip() or None,
                designation=(row.get("designation") or "").strip() or None,
                employment_status="active",
                joining_date=joining_date_val,
            )
            await self.repo.create_employee(emp)
            created += 1

        await self.repo.session.commit()
        return BulkImportResultResponse(
            created_count=created,
            skipped_count=skipped,
            errors=errors,
        )
