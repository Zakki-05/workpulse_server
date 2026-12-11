import uuid
from datetime import date

from pydantic import BaseModel


class DailyAttendanceTrendItem(BaseModel):
    work_date: date
    present_count: int
    late_count: int
    half_day_count: int


class DepartmentAttendanceItem(BaseModel):
    department_id: uuid.UUID | None = None
    department_name: str
    total_employees: int
    present_count: int


class DashboardAnalyticsResponse(BaseModel):
    as_of_date: date
    total_employees: int
    present_today: int
    absent_today: int
    late_today: int
    currently_working: int
    pending_leave_requests: int
    pending_timesheets: int
    average_work_hours: float
    total_overtime_hours: float
    weekly_trend: list[DailyAttendanceTrendItem]
    department_breakdown: list[DepartmentAttendanceItem]


class AttendanceReportRow(BaseModel):
    employee_id: uuid.UUID
    employee_code: str
    full_name: str
    department_name: str | None = None
    work_date: date
    status: str
    work_minutes: int
    break_minutes: int
    overtime_minutes: int
    is_late: bool
    late_minutes: int


class WorkHoursReportRow(BaseModel):
    employee_id: uuid.UUID
    employee_code: str
    full_name: str
    days_worked: int
    total_work_hours: float
    total_break_hours: float
    total_overtime_hours: float
    billable_hours: float


class OvertimeAnomalyItem(BaseModel):
    employee_id: uuid.UUID
    employee_code: str
    full_name: str
    overtime_hours: float


class IntelligentAnalyticsResponse(BaseModel):
    period_days: int
    workforce_utilization_pct: float
    absenteeism_rate_pct: float
    average_overtime_hours: float
    overtime_anomalies: list[OvertimeAnomalyItem]
