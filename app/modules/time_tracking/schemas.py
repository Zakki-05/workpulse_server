import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel


class LiveTimerResponse(BaseModel):
    is_clocked_in: bool
    is_on_break: bool
    clock_in_at: datetime | None = None
    break_start_at: datetime | None = None
    elapsed_work_seconds: int
    elapsed_break_seconds: int
    server_utc_now: datetime


class DailyWorkBreakdown(BaseModel):
    work_date: date
    work_minutes: int
    break_minutes: int
    overtime_minutes: int
    billable_minutes: int
    non_billable_minutes: int


class TimeSummaryResponse(BaseModel):
    period: Literal["daily", "weekly", "monthly"]
    start_date: date
    end_date: date
    employee_id: uuid.UUID
    total_work_minutes: int
    total_break_minutes: int
    overtime_minutes: int
    billable_minutes: int
    non_billable_minutes: int
    days_worked: int
    daily_breakdown: list[DailyWorkBreakdown]
