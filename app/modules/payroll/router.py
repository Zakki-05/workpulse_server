import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException
from app.database.session import get_db
from app.dependencies.permissions import require_permissions
from app.dependencies.tenant import TenantContext
from app.modules.employees.models import Employee
from app.modules.payroll.models import PayrollRun, Payslip, SalaryStructure
from app.modules.payroll.schemas import (
    PayrollRunCreateRequest,
    PayrollRunResponse,
    PayslipResponse,
    SalaryStructureResponse,
    SalaryStructureUpsertRequest,
)

router = APIRouter(prefix="/payroll", tags=["ERP - Payroll"])


def _can_read_all(tenant: TenantContext) -> bool:
    return tenant.user.is_super_admin or "payroll:read" in tenant.permissions


async def _get_own_employee(db: AsyncSession, tenant: TenantContext) -> Employee | None:
    res = await db.execute(
        select(Employee).where(
            Employee.organization_id == tenant.organization_id,
            Employee.user_id == tenant.user.id,
        )
    )
    return res.scalar_one_or_none()


@router.get("/salaries", response_model=list[SalaryStructureResponse])
async def list_salary_structures(
    tenant: TenantContext = Depends(require_permissions("organizations:read")),
    db: AsyncSession = Depends(get_db),
) -> list[SalaryStructureResponse]:
    stmt = (
        select(SalaryStructure, Employee.full_name, Employee.employee_code)
        .join(Employee, Employee.id == SalaryStructure.employee_id)
        .where(SalaryStructure.organization_id == tenant.organization_id)
        .order_by(Employee.employee_code)
    )
    if not _can_read_all(tenant):
        own = await _get_own_employee(db, tenant)
        if own is None:
            return []
        stmt = stmt.where(SalaryStructure.employee_id == own.id)

    rows = (await db.execute(stmt)).all()
    return [
        SalaryStructureResponse(
            id=sal.id,
            organization_id=sal.organization_id,
            employee_id=sal.employee_id,
            employee_name=emp_name,
            employee_code=emp_code,
            currency=sal.currency,
            base_salary=float(sal.base_salary),
            allowances=float(sal.allowances),
            deductions=float(sal.deductions),
            tax_rate_percent=float(sal.tax_rate_percent),
            effective_from=sal.effective_from,
            pay_frequency=sal.pay_frequency,
            created_at=sal.created_at,
            updated_at=sal.updated_at,
        )
        for sal, emp_name, emp_code in rows
    ]


@router.post("/salaries", response_model=SalaryStructureResponse, status_code=status.HTTP_201_CREATED)
async def upsert_salary_structure(
    payload: SalaryStructureUpsertRequest,
    tenant: TenantContext = Depends(require_permissions("payroll:manage")),
    db: AsyncSession = Depends(get_db),
) -> SalaryStructureResponse:
    emp = (
        await db.execute(
            select(Employee).where(
                Employee.id == payload.employee_id,
                Employee.organization_id == tenant.organization_id,
            )
        )
    ).scalar_one_or_none()
    if emp is None:
        raise AppException(
            code="EMPLOYEE_NOT_FOUND",
            message="Employee not found in this organization.",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    existing = (
        await db.execute(
            select(SalaryStructure).where(
                SalaryStructure.organization_id == tenant.organization_id,
                SalaryStructure.employee_id == payload.employee_id,
            )
        )
    ).scalar_one_or_none()

    if existing is None:
        existing = SalaryStructure(
            organization_id=tenant.organization_id,
            employee_id=payload.employee_id,
            currency=payload.currency.upper(),
            base_salary=payload.base_salary,
            allowances=payload.allowances,
            deductions=payload.deductions,
            tax_rate_percent=payload.tax_rate_percent,
            effective_from=payload.effective_from,
            pay_frequency=payload.pay_frequency,
        )
        db.add(existing)
    else:
        existing.currency = payload.currency.upper()
        existing.base_salary = payload.base_salary
        existing.allowances = payload.allowances
        existing.deductions = payload.deductions
        existing.tax_rate_percent = payload.tax_rate_percent
        existing.effective_from = payload.effective_from
        existing.pay_frequency = payload.pay_frequency

    await db.commit()
    await db.refresh(existing)
    return SalaryStructureResponse(
        id=existing.id,
        organization_id=existing.organization_id,
        employee_id=existing.employee_id,
        employee_name=emp.full_name,
        employee_code=emp.employee_code,
        currency=existing.currency,
        base_salary=float(existing.base_salary),
        allowances=float(existing.allowances),
        deductions=float(existing.deductions),
        tax_rate_percent=float(existing.tax_rate_percent),
        effective_from=existing.effective_from,
        pay_frequency=existing.pay_frequency,
        created_at=existing.created_at,
        updated_at=existing.updated_at,
    )


@router.get("/runs", response_model=list[PayrollRunResponse])
async def list_payroll_runs(
    tenant: TenantContext = Depends(require_permissions("organizations:read")),
    db: AsyncSession = Depends(get_db),
) -> list[PayrollRunResponse]:
    if not _can_read_all(tenant):
        return []
    rows = (
        await db.execute(
            select(PayrollRun)
            .where(PayrollRun.organization_id == tenant.organization_id)
            .order_by(PayrollRun.period_start.desc())
        )
    ).scalars().all()
    return [PayrollRunResponse.model_validate(r) for r in rows]


@router.post("/runs", response_model=PayrollRunResponse, status_code=status.HTTP_201_CREATED)
async def create_payroll_run(
    payload: PayrollRunCreateRequest,
    tenant: TenantContext = Depends(require_permissions("payroll:manage")),
    db: AsyncSession = Depends(get_db),
) -> PayrollRunResponse:
    if payload.period_end < payload.period_start:
        raise AppException(
            code="INVALID_PERIOD",
            message="period_end must be on or after period_start.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    dup = (
        await db.execute(
            select(PayrollRun).where(
                PayrollRun.organization_id == tenant.organization_id,
                PayrollRun.period_start == payload.period_start,
                PayrollRun.period_end == payload.period_end,
            )
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise AppException(
            code="PAYROLL_RUN_EXISTS",
            message="A payroll run already exists for this period.",
            status_code=status.HTTP_409_CONFLICT,
        )

    salaries = (
        await db.execute(
            select(SalaryStructure).where(
                SalaryStructure.organization_id == tenant.organization_id
            )
        )
    ).scalars().all()
    if not salaries:
        raise AppException(
            code="NO_SALARY_STRUCTURES",
            message="Add at least one employee salary structure before generating a payroll run.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    run = PayrollRun(
        organization_id=tenant.organization_id,
        title=payload.title,
        period_start=payload.period_start,
        period_end=payload.period_end,
        status="draft",
        currency=payload.currency.upper(),
        notes=payload.notes,
        processed_by_user_id=tenant.user.id,
    )
    db.add(run)
    await db.flush()

    total_gross = 0.0
    total_deductions = 0.0
    total_net = 0.0

    for sal in salaries:
        base = float(sal.base_salary)
        allow = float(sal.allowances)
        ded = float(sal.deductions)
        tax_rate = float(sal.tax_rate_percent)
        gross = round(base + allow, 2)
        tax = round(gross * (tax_rate / 100.0), 2)
        net = round(max(gross - ded - tax, 0.0), 2)

        db.add(
            Payslip(
                organization_id=tenant.organization_id,
                payroll_run_id=run.id,
                employee_id=sal.employee_id,
                currency=sal.currency,
                base_salary=base,
                allowances=allow,
                gross_pay=gross,
                deductions=ded,
                tax_amount=tax,
                net_pay=net,
                status="draft",
            )
        )
        total_gross += gross
        total_deductions += round(ded + tax, 2)
        total_net += net

    run.employee_count = len(salaries)
    run.total_gross = round(total_gross, 2)
    run.total_deductions = round(total_deductions, 2)
    run.total_net = round(total_net, 2)

    await db.commit()
    await db.refresh(run)
    return PayrollRunResponse.model_validate(run)


@router.post("/runs/{run_id}/finalize", response_model=PayrollRunResponse)
async def finalize_payroll_run(
    run_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permissions("payroll:manage")),
    db: AsyncSession = Depends(get_db),
) -> PayrollRunResponse:
    run = (
        await db.execute(
            select(PayrollRun).where(
                PayrollRun.id == run_id,
                PayrollRun.organization_id == tenant.organization_id,
            )
        )
    ).scalar_one_or_none()
    if run is None:
        raise AppException(
            code="PAYROLL_RUN_NOT_FOUND",
            message="Payroll run not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    now = datetime.now(UTC)
    run.status = "paid"
    run.processed_at = now
    run.processed_by_user_id = tenant.user.id

    payslips = (
        await db.execute(
            select(Payslip).where(
                Payslip.payroll_run_id == run.id,
                Payslip.organization_id == tenant.organization_id,
            )
        )
    ).scalars().all()
    for p in payslips:
        p.status = "paid"
        p.paid_at = now

    await db.commit()
    await db.refresh(run)
    return PayrollRunResponse.model_validate(run)


@router.get("/payslips", response_model=list[PayslipResponse])
async def list_payslips(
    payroll_run_id: uuid.UUID | None = Query(default=None),
    employee_id: uuid.UUID | None = Query(default=None),
    tenant: TenantContext = Depends(require_permissions("organizations:read")),
    db: AsyncSession = Depends(get_db),
) -> list[PayslipResponse]:
    stmt = (
        select(Payslip, Employee.full_name, Employee.employee_code, PayrollRun.title)
        .join(Employee, Employee.id == Payslip.employee_id)
        .join(PayrollRun, PayrollRun.id == Payslip.payroll_run_id)
        .where(Payslip.organization_id == tenant.organization_id)
        .order_by(Payslip.created_at.desc())
    )
    if payroll_run_id:
        stmt = stmt.where(Payslip.payroll_run_id == payroll_run_id)

    if _can_read_all(tenant):
        if employee_id:
            stmt = stmt.where(Payslip.employee_id == employee_id)
    else:
        own = await _get_own_employee(db, tenant)
        if own is None:
            return []
        stmt = stmt.where(Payslip.employee_id == own.id)

    rows = (await db.execute(stmt)).all()
    return [
        PayslipResponse(
            id=p.id,
            organization_id=p.organization_id,
            payroll_run_id=p.payroll_run_id,
            employee_id=p.employee_id,
            employee_name=emp_name,
            employee_code=emp_code,
            run_title=run_title,
            currency=p.currency,
            base_salary=float(p.base_salary),
            allowances=float(p.allowances),
            gross_pay=float(p.gross_pay),
            deductions=float(p.deductions),
            tax_amount=float(p.tax_amount),
            net_pay=float(p.net_pay),
            status=p.status,
            paid_at=p.paid_at,
            created_at=p.created_at,
        )
        for p, emp_name, emp_code, run_title in rows
    ]
