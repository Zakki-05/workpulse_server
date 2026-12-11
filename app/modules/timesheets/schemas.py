import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class TimesheetGenerateRequest(BaseModel):
    period_type: Literal["daily", "weekly", "monthly"] = "weekly"
    reference_date: date
    employee_id: uuid.UUID | None = None


class TimesheetRejectRequest(BaseModel):
    comment: str = Field(min_length=3, max_length=500)


class TimesheetEntryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    attendance_record_id: uuid.UUID
    work_date: date
    regular_minutes: int
    overtime_minutes: int
    break_minutes: int
    billable_minutes: int
    notes: str | None = None


class TimesheetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    employee_id: uuid.UUID
    period_type: str
    start_date: date
    end_date: date
    status: str
    total_regular_minutes: int
    total_overtime_minutes: int
    total_break_minutes: int
    total_billable_minutes: int
    submitted_at: datetime | None = None
    reviewed_by_id: uuid.UUID | None = None
    reviewed_at: datetime | None = None
    rejection_comment: str | None = None
    locked_at: datetime | None = None
    entries: list[TimesheetEntryResponse] = Field(default_factory=list)
