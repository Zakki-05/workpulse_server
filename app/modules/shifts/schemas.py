import uuid
from datetime import date, datetime
from typing import Any
from zoneinfo import available_timezones

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ShiftCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    code: str | None = Field(default=None, max_length=32)
    start_time: str = Field(pattern=r"^\d{2}:\d{2}$")
    end_time: str = Field(pattern=r"^\d{2}:\d{2}$")
    is_overnight: bool | None = None
    grace_period_minutes: int = Field(default=15, ge=0, le=120)
    break_duration_minutes: int = Field(default=30, ge=0, le=180)
    working_days: list[int] = Field(default_factory=lambda: [1, 2, 3, 4, 5])
    rotation_pattern: dict[str, Any] | None = None
    timezone: str | None = Field(default=None, max_length=64)

    @field_validator("working_days")
    @classmethod
    def validate_working_days(cls, v: list[int]) -> list[int]:
        if not v or any(d < 1 or d > 7 for d in v):
            raise ValueError("Working days must be ISO weekdays between 1 and 7.")
        return sorted(set(v))

    @field_validator("timezone")
    @classmethod
    def validate_tz(cls, v: str | None) -> str | None:
        if v is not None and v not in available_timezones():
            raise ValueError(f"Unknown IANA timezone: {v}")
        return v


class ShiftUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    code: str | None = Field(default=None, max_length=32)
    start_time: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    end_time: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    is_overnight: bool | None = None
    grace_period_minutes: int | None = Field(default=None, ge=0, le=120)
    break_duration_minutes: int | None = Field(default=None, ge=0, le=180)
    working_days: list[int] | None = None
    rotation_pattern: dict[str, Any] | None = None
    timezone: str | None = Field(default=None, max_length=64)
    is_active: bool | None = None


class ShiftResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    code: str | None = None
    start_time: str
    end_time: str
    is_overnight: bool
    grace_period_minutes: int
    break_duration_minutes: int
    working_days: list[int]
    rotation_pattern: dict[str, Any] | None = None
    timezone: str | None = None
    is_active: bool


class ShiftAssignRequest(BaseModel):
    shift_id: uuid.UUID
    employee_id: uuid.UUID
    effective_from: date
    effective_to: date | None = None
    is_recurring: bool = True


class ShiftAssignmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    shift_id: uuid.UUID
    employee_id: uuid.UUID
    effective_from: date
    effective_to: date | None = None
    is_recurring: bool
    status: str


class ShiftCalendarEntry(BaseModel):
    shift_date: date
    employee_id: uuid.UUID
    shift_id: uuid.UUID
    shift_name: str
    is_overnight: bool
    timezone: str
    start_at_utc: datetime
    end_at_utc: datetime


class ShiftChangeCreateRequest(BaseModel):
    requested_shift_id: uuid.UUID
    requested_date: date
    reason: str = Field(min_length=5, max_length=500)


class ShiftChangeReviewRequest(BaseModel):
    comment: str | None = Field(default=None, max_length=500)


class ShiftChangeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    employee_id: uuid.UUID
    current_shift_id: uuid.UUID | None = None
    requested_shift_id: uuid.UUID
    requested_date: date
    reason: str
    status: str
    reviewed_by_id: uuid.UUID | None = None
    reviewed_at: datetime | None = None
    review_comment: str | None = None
