import uuid

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException
from app.core.pagination import PaginatedResponse, PaginationParams
from app.database.session import get_db
from app.dependencies.permissions import require_permissions
from app.dependencies.tenant import TenantContext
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
from app.modules.employees.service import EmployeeService

router = APIRouter(tags=["Workforce Structure & Employees"])


def get_employee_service(db: AsyncSession = Depends(get_db)) -> EmployeeService:
    return EmployeeService(EmployeeRepository(db))


# --- Departments ---
@router.get("/departments", response_model=list[DepartmentResponse])
async def list_departments(
    tenant: TenantContext = Depends(require_permissions("employees:read")),
    service: EmployeeService = Depends(get_employee_service),
) -> list[DepartmentResponse]:
    return await service.list_departments(tenant.organization_id)


@router.post("/departments", response_model=DepartmentResponse, status_code=status.HTTP_201_CREATED)
async def create_department(
    payload: DepartmentCreateRequest,
    tenant: TenantContext = Depends(require_permissions("departments:manage")),
    service: EmployeeService = Depends(get_employee_service),
) -> DepartmentResponse:
    return await service.create_department(tenant.organization_id, payload)


@router.put("/departments/{department_id}", response_model=DepartmentResponse)
async def update_department(
    department_id: uuid.UUID,
    payload: DepartmentUpdateRequest,
    tenant: TenantContext = Depends(require_permissions("departments:manage")),
    service: EmployeeService = Depends(get_employee_service),
) -> DepartmentResponse:
    return await service.update_department(tenant.organization_id, department_id, payload)


@router.delete("/departments/{department_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_department(
    department_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permissions("departments:manage")),
    service: EmployeeService = Depends(get_employee_service),
) -> None:
    await service.delete_department(tenant.organization_id, department_id)


# --- Teams ---
@router.get("/teams", response_model=list[TeamResponse])
async def list_teams(
    department_id: uuid.UUID | None = Query(default=None),
    tenant: TenantContext = Depends(require_permissions("employees:read")),
    service: EmployeeService = Depends(get_employee_service),
) -> list[TeamResponse]:
    return await service.list_teams(tenant.organization_id, department_id=department_id)


@router.post("/teams", response_model=TeamResponse, status_code=status.HTTP_201_CREATED)
async def create_team(
    payload: TeamCreateRequest,
    tenant: TenantContext = Depends(require_permissions("departments:manage")),
    service: EmployeeService = Depends(get_employee_service),
) -> TeamResponse:
    return await service.create_team(tenant.organization_id, payload)


@router.put("/teams/{team_id}", response_model=TeamResponse)
async def update_team(
    team_id: uuid.UUID,
    payload: TeamUpdateRequest,
    tenant: TenantContext = Depends(require_permissions("departments:manage")),
    service: EmployeeService = Depends(get_employee_service),
) -> TeamResponse:
    return await service.update_team(tenant.organization_id, team_id, payload)


@router.delete("/teams/{team_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_team(
    team_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permissions("departments:manage")),
    service: EmployeeService = Depends(get_employee_service),
) -> None:
    await service.delete_team(tenant.organization_id, team_id)


# --- Office Locations ---
@router.get("/locations", response_model=list[OfficeLocationResponse])
async def list_locations(
    tenant: TenantContext = Depends(require_permissions("organizations:read")),
    service: EmployeeService = Depends(get_employee_service),
) -> list[OfficeLocationResponse]:
    return await service.list_locations(tenant.organization_id)


@router.post(
    "/locations", response_model=OfficeLocationResponse, status_code=status.HTTP_201_CREATED
)
async def create_location(
    payload: OfficeLocationCreateRequest,
    tenant: TenantContext = Depends(require_permissions("settings:manage")),
    service: EmployeeService = Depends(get_employee_service),
) -> OfficeLocationResponse:
    return await service.create_location(tenant.organization_id, payload)


@router.put("/locations/{location_id}", response_model=OfficeLocationResponse)
async def update_location(
    location_id: uuid.UUID,
    payload: OfficeLocationUpdateRequest,
    tenant: TenantContext = Depends(require_permissions("settings:manage")),
    service: EmployeeService = Depends(get_employee_service),
) -> OfficeLocationResponse:
    return await service.update_location(tenant.organization_id, location_id, payload)


@router.delete("/locations/{location_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_location(
    location_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permissions("settings:manage")),
    service: EmployeeService = Depends(get_employee_service),
) -> None:
    await service.delete_location(tenant.organization_id, location_id)


# --- Employees ---
@router.get("/employees", response_model=PaginatedResponse[EmployeeResponse])
async def list_employees(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None),
    department_id: uuid.UUID | None = Query(default=None),
    team_id: uuid.UUID | None = Query(default=None),
    employment_status: str | None = Query(default=None),
    manager_id: uuid.UUID | None = Query(default=None),
    tenant: TenantContext = Depends(require_permissions("employees:read")),
    service: EmployeeService = Depends(get_employee_service),
) -> PaginatedResponse[EmployeeResponse]:
    return await service.list_employees(
        tenant.organization_id,
        PaginationParams(page=page, page_size=page_size),
        search=search,
        department_id=department_id,
        team_id=team_id,
        employment_status=employment_status,
        manager_id=manager_id,
    )


@router.get("/employees/me", response_model=EmployeeResponse)
async def get_my_employee_profile(
    tenant: TenantContext = Depends(require_permissions("organizations:read")),
    service: EmployeeService = Depends(get_employee_service),
) -> EmployeeResponse:
    return await service.get_my_employee_profile(tenant.organization_id, tenant.user.id)


@router.post("/employees", response_model=EmployeeResponse, status_code=status.HTTP_201_CREATED)
async def create_employee(
    payload: EmployeeCreateRequest,
    tenant: TenantContext = Depends(require_permissions("employees:write")),
    service: EmployeeService = Depends(get_employee_service),
) -> EmployeeResponse:
    return await service.create_employee(tenant.organization_id, payload)


_MAX_CSV_IMPORT_BYTES = 5 * 1024 * 1024  # 5 MB


@router.post("/employees/import", response_model=BulkImportResultResponse)
async def import_employees_csv(
    file: UploadFile = File(...),
    tenant: TenantContext = Depends(require_permissions("employees:write")),
    service: EmployeeService = Depends(get_employee_service),
) -> BulkImportResultResponse:
    raw = await file.read(_MAX_CSV_IMPORT_BYTES + 1)
    if len(raw) > _MAX_CSV_IMPORT_BYTES:
        raise AppException(
            code="FILE_TOO_LARGE",
            message="CSV file must not exceed 5 MB.",
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
        )
    try:
        csv_text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise AppException(
            code="INVALID_FILE_ENCODING",
            message="CSV file must be valid UTF-8 text.",
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc
    return await service.bulk_import_csv(tenant.organization_id, csv_text)


@router.get("/employees/{employee_id}", response_model=EmployeeResponse)
async def get_employee(
    employee_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permissions("employees:read")),
    service: EmployeeService = Depends(get_employee_service),
) -> EmployeeResponse:
    return await service.get_employee(tenant.organization_id, employee_id)


@router.put("/employees/{employee_id}", response_model=EmployeeResponse)
async def update_employee(
    employee_id: uuid.UUID,
    payload: EmployeeUpdateRequest,
    tenant: TenantContext = Depends(require_permissions("employees:write")),
    service: EmployeeService = Depends(get_employee_service),
) -> EmployeeResponse:
    return await service.update_employee(tenant.organization_id, employee_id, payload)


@router.delete("/employees/{employee_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_employee(
    employee_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permissions("employees:write")),
    service: EmployeeService = Depends(get_employee_service),
) -> None:
    await service.delete_employee(tenant.organization_id, employee_id)
