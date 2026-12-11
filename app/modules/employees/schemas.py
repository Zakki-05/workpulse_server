import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

EmploymentStatus = Literal["active", "probation", "on_notice", "terminated", "inactive"]


class DepartmentCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    code: str | None = Field(default=None, max_length=32)
    description: str | None = Field(default=None, max_length=255)


class DepartmentUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=150)
    code: str | None = Field(default=None, max_length=32)
    description: str | None = Field(default=None, max_length=255)


class DepartmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    code: str | None = None
    description: str | None = None


class TeamCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    department_id: uuid.UUID | None = None
    description: str | None = Field(default=None, max_length=255)


class TeamUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=150)
    department_id: uuid.UUID | None = None
    description: str | None = Field(default=None, max_length=255)


class TeamResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    department_id: uuid.UUID | None = None
    name: str
    description: str | None = None


class OfficeLocationCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    address: str | None = Field(default=None, max_length=300)
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    geofence_radius_meters: int = Field(default=150, ge=10, le=10000)
    is_active: bool = True


class OfficeLocationUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=150)
    address: str | None = Field(default=None, max_length=300)
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    geofence_radius_meters: int | None = Field(default=None, ge=10, le=10000)
    is_active: bool | None = None


class OfficeLocationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    address: str | None = None
    latitude: float
    longitude: float
    geofence_radius_meters: int
    is_active: bool


class EmployeeCreateRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    employee_code: str | None = Field(default=None, max_length=32)
    phone: str | None = Field(default=None, max_length=32)
    designation: str | None = Field(default=None, max_length=120)
    department_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None
    manager_id: uuid.UUID | None = None
    default_location_id: uuid.UUID | None = None
    employment_status: EmploymentStatus = "active"
    joining_date: date | None = None
    profile_picture_url: str | None = Field(default=None, max_length=512)
    user_id: uuid.UUID | None = None


class EmployeeUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    phone: str | None = Field(default=None, max_length=32)
    designation: str | None = Field(default=None, max_length=120)
    department_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None
    manager_id: uuid.UUID | None = None
    default_location_id: uuid.UUID | None = None
    employment_status: EmploymentStatus | None = None
    joining_date: date | None = None
    profile_picture_url: str | None = Field(default=None, max_length=512)


class EmployeeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    user_id: uuid.UUID | None = None
    employee_code: str
    full_name: str
    email: str
    phone: str | None = None
    designation: str | None = None
    department_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None
    manager_id: uuid.UUID | None = None
    default_location_id: uuid.UUID | None = None
    employment_status: str
    joining_date: date | None = None
    profile_picture_url: str | None = None
    created_at: datetime
    updated_at: datetime


class BulkImportResultResponse(BaseModel):
    created_count: int
    skipped_count: int
    errors: list[str]
