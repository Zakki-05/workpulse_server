import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from app.core.timezone import org_local_date
from app.dependencies.tenant import TenantContext
from app.integrations.exports.service import (
    export_csv_bytes,
    export_excel_bytes,
    export_pdf_bytes,
)
from app.modules.reports.repository import ReportsRepository
from app.modules.reports.schemas import (
    AttendanceReportRow,
    DailyAttendanceTrendItem,
    DashboardAnalyticsResponse,
    DepartmentAttendanceItem,
    IntelligentAnalyticsResponse,
    OvertimeAnomalyItem,
    WorkHoursReportRow,
)


class ReportsService:
    """Real-time database-backed workforce analytics and export service."""

    def __init__(self, repo: ReportsRepository) -> None:
        self.repo = repo

    async def get_dashboard(self, tenant: TenantContext) -> DashboardAnalyticsResponse:
        today = org_local_date(datetime.now(UTC), tenant.organization.timezone)
        week_start = today - timedelta(days=6)

        total_employees = await self.repo.count_active_employees(tenant.organization_id)
        currently_working = await self.repo.count_currently_working(tenant.organization_id)
        pending_leaves = await self.repo.count_pending_leaves(tenant.organization_id)
        pending_timesheets = await self.repo.count_pending_timesheets(tenant.organization_id)

        rows = await self.repo.get_attendance_with_employees(
            tenant.organization_id, start_date=week_start, end_date=today
        )
        emp_depts = await self.repo.list_employees_with_departments(tenant.organization_id)

        today_present_ids: set[uuid.UUID] = set()
        today_late_ids: set[uuid.UUID] = set()
        trend_map: dict[date, dict[str, set[uuid.UUID]]] = defaultdict(
            lambda: {"present": set(), "late": set(), "half_day": set()}
        )
        total_work_mins = 0
        total_ot_mins = 0
        completed_count = 0

        for rec, emp, _dept in rows:
            trend_map[rec.work_date]["present"].add(emp.id)
            if rec.is_late:
                trend_map[rec.work_date]["late"].add(emp.id)
            if rec.status == "half_day":
                trend_map[rec.work_date]["half_day"].add(emp.id)
            if rec.work_date == today:
                today_present_ids.add(emp.id)
                if rec.is_late:
                    today_late_ids.add(emp.id)
            if rec.clock_out_at is not None:
                total_work_mins += rec.total_work_minutes
                total_ot_mins += rec.overtime_minutes
                completed_count += 1

        weekly_trend: list[DailyAttendanceTrendItem] = []
        cursor = week_start
        while cursor <= today:
            bucket = trend_map[cursor]
            weekly_trend.append(
                DailyAttendanceTrendItem(
                    work_date=cursor,
                    present_count=len(bucket["present"]),
                    late_count=len(bucket["late"]),
                    half_day_count=len(bucket["half_day"]),
                )
            )
            cursor += timedelta(days=1)

        dept_totals: dict[tuple[uuid.UUID | None, str], int] = defaultdict(int)
        dept_present: dict[tuple[uuid.UUID | None, str], int] = defaultdict(int)
        for emp, dept in emp_depts:
            key = (dept.id, dept.name) if dept else (None, "Unassigned")
            dept_totals[key] += 1
            if emp.id in today_present_ids:
                dept_present[key] += 1

        dept_breakdown = [
            DepartmentAttendanceItem(
                department_id=dept_id,
                department_name=dept_name,
                total_employees=count,
                present_count=dept_present[(dept_id, dept_name)],
            )
            for (dept_id, dept_name), count in sorted(dept_totals.items(), key=lambda x: x[0][1])
        ]

        present_today = len(today_present_ids)
        absent_today = max(0, total_employees - present_today)
        avg_hours = round((total_work_mins / completed_count) / 60.0, 2) if completed_count else 0.0
        ot_hours = round(total_ot_mins / 60.0, 2)

        return DashboardAnalyticsResponse(
            as_of_date=today,
            total_employees=total_employees,
            present_today=present_today,
            absent_today=absent_today,
            late_today=len(today_late_ids),
            currently_working=currently_working,
            pending_leave_requests=pending_leaves,
            pending_timesheets=pending_timesheets,
            average_work_hours=avg_hours,
            total_overtime_hours=ot_hours,
            weekly_trend=weekly_trend,
            department_breakdown=dept_breakdown,
        )

    async def get_attendance_report(
        self,
        tenant: TenantContext,
        *,
        start_date: date,
        end_date: date,
        department_id: uuid.UUID | None = None,
        employee_id: uuid.UUID | None = None,
    ) -> list[AttendanceReportRow]:
        rows = await self.repo.get_attendance_with_employees(
            tenant.organization_id,
            start_date=start_date,
            end_date=end_date,
            department_id=department_id,
            employee_id=employee_id,
        )
        return [
            AttendanceReportRow(
                employee_id=emp.id,
                employee_code=emp.employee_code,
                full_name=emp.full_name,
                department_name=dept.name if dept else None,
                work_date=rec.work_date,
                status=rec.status,
                work_minutes=rec.total_work_minutes,
                break_minutes=rec.total_break_minutes,
                overtime_minutes=rec.overtime_minutes,
                is_late=rec.is_late,
                late_minutes=rec.late_minutes,
            )
            for rec, emp, dept in rows
        ]

    async def get_work_hours_report(
        self,
        tenant: TenantContext,
        *,
        start_date: date,
        end_date: date,
        department_id: uuid.UUID | None = None,
        employee_id: uuid.UUID | None = None,
        only_overtime: bool = False,
    ) -> list[WorkHoursReportRow]:
        rows = await self.repo.get_attendance_with_employees(
            tenant.organization_id,
            start_date=start_date,
            end_date=end_date,
            department_id=department_id,
            employee_id=employee_id,
        )
        grouped: dict[uuid.UUID, dict] = {}
        for rec, emp, _dept in rows:
            bucket = grouped.setdefault(
                emp.id,
                {
                    "employee_id": emp.id,
                    "employee_code": emp.employee_code,
                    "full_name": emp.full_name,
                    "dates": set(),
                    "work_mins": 0,
                    "break_mins": 0,
                    "ot_mins": 0,
                    "bill_mins": 0,
                },
            )
            bucket["dates"].add(rec.work_date)
            bucket["work_mins"] += rec.total_work_minutes
            bucket["break_mins"] += rec.total_break_minutes
            bucket["ot_mins"] += rec.overtime_minutes
            bucket["bill_mins"] += rec.billable_minutes

        result: list[WorkHoursReportRow] = []
        for b in grouped.values():
            if only_overtime and b["ot_mins"] <= 0:
                continue
            result.append(
                WorkHoursReportRow(
                    employee_id=b["employee_id"],
                    employee_code=b["employee_code"],
                    full_name=b["full_name"],
                    days_worked=len(b["dates"]),
                    total_work_hours=round(b["work_mins"] / 60.0, 2),
                    total_break_hours=round(b["break_mins"] / 60.0, 2),
                    total_overtime_hours=round(b["ot_mins"] / 60.0, 2),
                    billable_hours=round(b["bill_mins"] / 60.0, 2),
                )
            )
        return sorted(result, key=lambda r: r.full_name)

    async def export_report(
        self,
        tenant: TenantContext,
        *,
        report_type: Literal["attendance", "work_hours", "overtime"],
        fmt: Literal["csv", "excel", "pdf"],
        start_date: date,
        end_date: date,
        department_id: uuid.UUID | None = None,
        employee_id: uuid.UUID | None = None,
    ) -> tuple[bytes, str, str]:
        if report_type == "attendance":
            data = await self.get_attendance_report(
                tenant,
                start_date=start_date,
                end_date=end_date,
                department_id=department_id,
                employee_id=employee_id,
            )
            headers = ["Code", "Employee", "Department", "Date", "Status", "Work (m)", "OT (m)"]
            rows = [
                [
                    r.employee_code,
                    r.full_name,
                    r.department_name or "-",
                    r.work_date.isoformat(),
                    r.status,
                    r.work_minutes,
                    r.overtime_minutes,
                ]
                for r in data
            ]
        else:
            data = await self.get_work_hours_report(
                tenant,
                start_date=start_date,
                end_date=end_date,
                department_id=department_id,
                employee_id=employee_id,
                only_overtime=(report_type == "overtime"),
            )
            headers = [
                "Code",
                "Employee",
                "Days",
                "Work (h)",
                "Break (h)",
                "OT (h)",
                "Billable (h)",
            ]
            rows = [
                [
                    r.employee_code,
                    r.full_name,
                    r.days_worked,
                    r.total_work_hours,
                    r.total_break_hours,
                    r.total_overtime_hours,
                    r.billable_hours,
                ]
                for r in data
            ]

        title = f"{report_type.replace('_', ' ').title()} Report ({start_date} to {end_date})"
        base_name = f"{report_type}_{start_date}_{end_date}"
        if fmt == "csv":
            return export_csv_bytes(headers, rows), "text/csv", f"{base_name}.csv"
        if fmt == "excel":
            return (
                export_excel_bytes(report_type, headers, rows),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                f"{base_name}.xlsx",
            )
        return export_pdf_bytes(title, headers, rows), "application/pdf", f"{base_name}.pdf"

    async def get_intelligent_analytics(
        self, tenant: TenantContext, *, days: int = 30
    ) -> IntelligentAnalyticsResponse:
        today = org_local_date(datetime.now(UTC), tenant.organization.timezone)
        start = today - timedelta(days=days - 1)
        total_employees = await self.repo.count_active_employees(tenant.organization_id)
        work_rows = await self.get_work_hours_report(
            tenant, start_date=start, end_date=today
        )

        expected_workdays = max(1, int(days * 5 / 7))
        expected_total_hours = total_employees * expected_workdays * 8.0
        actual_work_hours = sum(r.total_work_hours for r in work_rows)
        utilization_pct = (
            round(min(100.0, (actual_work_hours / expected_total_hours) * 100.0), 2)
            if expected_total_hours > 0
            else 0.0
        )

        total_expected_emp_days = total_employees * expected_workdays
        actual_emp_days = sum(r.days_worked for r in work_rows)
        absenteeism_pct = (
            round(
                max(
                    0.0,
                    ((total_expected_emp_days - actual_emp_days) / total_expected_emp_days) * 100.0,
                ),
                2,
            )
            if total_expected_emp_days > 0
            else 0.0
        )

        avg_ot = (
            round(sum(r.total_overtime_hours for r in work_rows) / len(work_rows), 2)
            if work_rows
            else 0.0
        )
        anomaly_threshold = max(10.0, avg_ot * 2.0)
        anomalies = [
            OvertimeAnomalyItem(
                employee_id=r.employee_id,
                employee_code=r.employee_code,
                full_name=r.full_name,
                overtime_hours=r.total_overtime_hours,
            )
            for r in work_rows
            if r.total_overtime_hours > anomaly_threshold
        ]

        return IntelligentAnalyticsResponse(
            period_days=days,
            workforce_utilization_pct=utilization_pct,
            absenteeism_rate_pct=absenteeism_pct,
            average_overtime_hours=avg_ot,
            overtime_anomalies=anomalies,
        )
