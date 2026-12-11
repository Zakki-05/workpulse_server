import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class LeaveTypeCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    code: str = Field(min_length=2, max_length=32)
    default_days_per_year: float = Field(default=12.0, ge=0.0, le=365.0)
    is_paid: bool = True
    requires_approval: bool = True
    allow_half_day: bool = True


class LeaveTypeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    code: str
    default_days_per_year: float
    is_paid: bool
    requires_approval: bool
    allow_half_day: bool
    is_active: bool


class LeaveBalanceAllocateRequest(BaseModel):
    employee_id: uuid.UUID
    leave_type_id: uuid.UUID
    year: int = Field(ge=2000, le=2100)
    allocated_days: float = Field(ge=0.0, le=365.0)
    carried_forward_days: float = Field(default=0.0, ge=0.0, le=365.0)


class LeaveBalanceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    employee_id: uuid.UUID
    leave_type_id: uuid.UUID
    year: int
    allocated_days: float
    used_days: float
    pending_days: float
    carried_forward_days: float
    available_days: float


class LeaveApplyRequest(BaseModel):
    leave_type_id: uuid.UUID
    start_date: date
    end_date: date
    is_half_day: bool = False
    reason: str = Field(min_length=3, max_length=500)


class LeaveReviewRequest(BaseModel):
    comment: str | None = Field(default=None, max_length=500)


class LeaveRequestResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    employee_id: uuid.UUID
    leave_type_id: uuid.UUID
    start_date: date
    end_date: date
    total_days: float
    is_half_day: bool
    reason: str
    status: str
    reviewed_by_id: uuid.UUID | None = None
    reviewed_at: datetime | None = None
    review_comment: str | None = None
    created_at: datetime
