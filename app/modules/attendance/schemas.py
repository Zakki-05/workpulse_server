import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ClockInRequest(BaseModel):
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    accuracy_meters: float | None = Field(default=None, ge=0.0)
    is_billable: bool = True
    notes: str | None = Field(default=None, max_length=500)


class ClockOutRequest(BaseModel):
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    accuracy_meters: float | None = Field(default=None, ge=0.0)
    notes: str | None = Field(default=None, max_length=500)


class BreakStartRequest(BaseModel):
    break_type: Literal["lunch", "short", "other"] = "short"
    notes: str | None = Field(default=None, max_length=255)


class BreakEndRequest(BaseModel):
    notes: str | None = Field(default=None, max_length=255)


class AttendanceCorrectionRequest(BaseModel):
    clock_in_at: datetime | None = None
    clock_out_at: datetime | None = None
    status: Literal[
        "present", "absent", "late", "half_day", "on_leave", "holiday", "weekend", "incomplete"
    ] | None = None
    is_billable: bool | None = None
    reason: str = Field(min_length=5, max_length=500)


class BreakRecordResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    break_start_at: datetime
    break_end_at: datetime | None = None
    duration_minutes: int
    break_type: str
    notes: str | None = None


class AttendanceRecordResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    employee_id: uuid.UUID
    work_date: date
    clock_in_at: datetime
    clock_out_at: datetime | None = None
    status: str
    total_work_minutes: int
    total_break_minutes: int
    overtime_minutes: int
    billable_minutes: int
    is_billable: bool
    is_late: bool
    late_minutes: int
    is_early_departure: bool
    early_departure_minutes: int
    is_geofence_verified: bool
    suspicious_flag: bool
    notes: str | None = None
    approved_by_id: uuid.UUID | None = None
    approved_at: datetime | None = None
    breaks: list[BreakRecordResponse] = Field(default_factory=list)


class TodayAttendanceResponse(BaseModel):
    is_clocked_in: bool
    is_on_break: bool
    active_session: AttendanceRecordResponse | None = None
    active_break: BreakRecordResponse | None = None
    elapsed_work_seconds: int = 0
    elapsed_break_seconds: int = 0
    today_records: list[AttendanceRecordResponse] = Field(default_factory=list)
