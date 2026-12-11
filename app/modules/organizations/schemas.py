import uuid
from datetime import date, datetime
from typing import Any
from zoneinfo import available_timezones

from pydantic import BaseModel, ConfigDict, Field, field_validator


class BreakPolicySchema(BaseModel):
    max_break_minutes_per_day: int = Field(default=60, ge=0, le=240)
    paid_breaks: bool = False


class OvertimePolicySchema(BaseModel):
    enabled: bool = True
    daily_threshold_hours: float = Field(default=8.0, ge=1.0, le=24.0)
    multiplier: float = Field(default=1.5, ge=1.0, le=5.0)


class OrganizationSettingsSchema(BaseModel):
    working_days: list[int] = Field(default_factory=lambda: [1, 2, 3, 4, 5])
    work_start_time: str = Field(default="09:00", pattern=r"^\d{2}:\d{2}$")
    work_end_time: str = Field(default="18:00", pattern=r"^\d{2}:\d{2}$")
    grace_period_minutes: int = Field(default=15, ge=0, le=120)
    half_day_hours: float = Field(default=4.0, ge=1.0, le=12.0)
    full_day_hours: float = Field(default=8.0, ge=1.0, le=24.0)
    geofence_required: bool = False
    break_policy: BreakPolicySchema = Field(default_factory=BreakPolicySchema)
    overtime_policy: OvertimePolicySchema = Field(default_factory=OvertimePolicySchema)

    @field_validator("working_days")
    @classmethod
    def validate_working_days(cls, v: list[int]) -> list[int]:
        if not v:
            raise ValueError("At least one working day must be configured.")
        if any(d < 1 or d > 7 for d in v):
            raise ValueError("Working days must be ISO weekdays between 1 (Mon) and 7 (Sun).")
        return sorted(set(v))


class OrganizationUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    timezone: str | None = Field(default=None, max_length=64)

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, v: str | None) -> str | None:
        if v is not None and v not in available_timezones():
            raise ValueError(f"Unknown IANA timezone: {v}")
        return v


class OrganizationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    timezone: str
    status: str
    settings: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class HolidayCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    holiday_date: date
    is_optional: bool = False
    description: str | None = Field(default=None, max_length=255)


class HolidayResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    holiday_date: date
    is_optional: bool
    description: str | None = None


class SubscriptionUpdateRequest(BaseModel):
    plan: str = Field(pattern=r"^(free|starter|professional|enterprise)$")


class SubscriptionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    plan: str
    status: str
    max_employees: int
    geofencing_enabled: bool
    facial_verification_enabled: bool
    advanced_analytics_enabled: bool
    current_period_end: datetime | None = None
