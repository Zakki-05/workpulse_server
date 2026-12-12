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
from app.modules.expenses.models import ExpenseClaim
from app.modules.expenses.schemas import (
    ExpenseClaimCreateRequest,
    ExpenseClaimResponse,
    ExpenseReviewRequest,
)

router = APIRouter(prefix="/expenses", tags=["ERP - Expenses"])


def _can_read_all(tenant: TenantContext) -> bool:
    return tenant.user.is_super_admin or "expenses:read" in tenant.permissions


async def _get_own_employee(db: AsyncSession, tenant: TenantContext) -> Employee | None:
    res = await db.execute(
        select(Employee).where(
            Employee.organization_id == tenant.organization_id,
            Employee.user_id == tenant.user.id,
        )
    )
    return res.scalar_one_or_none()


@router.get("", response_model=list[ExpenseClaimResponse])
async def list_expenses(
    status_filter: str | None = Query(default=None, alias="status"),
    tenant: TenantContext = Depends(require_permissions("organizations:read")),
    db: AsyncSession = Depends(get_db),
) -> list[ExpenseClaimResponse]:
    stmt = (
        select(ExpenseClaim, Employee.full_name, Employee.employee_code)
        .join(Employee, Employee.id == ExpenseClaim.employee_id)
        .where(ExpenseClaim.organization_id == tenant.organization_id)
        .order_by(ExpenseClaim.expense_date.desc(), ExpenseClaim.created_at.desc())
    )
    if status_filter:
        stmt = stmt.where(ExpenseClaim.status == status_filter)
    if not _can_read_all(tenant):
        own = await _get_own_employee(db, tenant)
        if own is None:
            return []
        stmt = stmt.where(ExpenseClaim.employee_id == own.id)

    rows = (await db.execute(stmt)).all()
    return [
        ExpenseClaimResponse(
            id=c.id,
            organization_id=c.organization_id,
            employee_id=c.employee_id,
            employee_name=emp_name,
            employee_code=emp_code,
            title=c.title,
            category=c.category,
            amount=float(c.amount),
            currency=c.currency,
            expense_date=c.expense_date,
            description=c.description,
            status=c.status,
            reviewed_at=c.reviewed_at,
            review_note=c.review_note,
            created_at=c.created_at,
        )
        for c, emp_name, emp_code in rows
    ]


@router.post("", response_model=ExpenseClaimResponse, status_code=status.HTTP_201_CREATED)
async def submit_expense(
    payload: ExpenseClaimCreateRequest,
    tenant: TenantContext = Depends(require_permissions("expenses:submit")),
    db: AsyncSession = Depends(get_db),
) -> ExpenseClaimResponse:
    own = await _get_own_employee(db, tenant)
    if own is None:
        raise AppException(
            code="EMPLOYEE_PROFILE_REQUIRED",
            message="An employee profile is required to submit an expense claim.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    claim = ExpenseClaim(
        organization_id=tenant.organization_id,
        employee_id=own.id,
        title=payload.title,
        category=payload.category.lower(),
        amount=payload.amount,
        currency=payload.currency.upper(),
        expense_date=payload.expense_date,
        description=payload.description,
        status="pending",
    )
    db.add(claim)
    await db.commit()
    await db.refresh(claim)

    return ExpenseClaimResponse(
        id=claim.id,
        organization_id=claim.organization_id,
        employee_id=claim.employee_id,
        employee_name=own.full_name,
        employee_code=own.employee_code,
        title=claim.title,
        category=claim.category,
        amount=float(claim.amount),
        currency=claim.currency,
        expense_date=claim.expense_date,
        description=claim.description,
        status=claim.status,
        reviewed_at=claim.reviewed_at,
        review_note=claim.review_note,
        created_at=claim.created_at,
    )


async def _review_claim(
    db: AsyncSession,
    tenant: TenantContext,
    claim_id: uuid.UUID,
    new_status: str,
    payload: ExpenseReviewRequest,
) -> ExpenseClaimResponse:
    row = (
        await db.execute(
            select(ExpenseClaim, Employee.full_name, Employee.employee_code)
            .join(Employee, Employee.id == ExpenseClaim.employee_id)
            .where(
                ExpenseClaim.id == claim_id,
                ExpenseClaim.organization_id == tenant.organization_id,
            )
        )
    ).first()
    if row is None:
        raise AppException(
            code="EXPENSE_NOT_FOUND",
            message="Expense claim not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    claim, emp_name, emp_code = row
    if claim.status != "pending":
        raise AppException(
            code="INVALID_EXPENSE_STATUS",
            message="Only pending expense claims can be reviewed.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    claim.status = new_status
    claim.reviewed_by_user_id = tenant.user.id
    claim.reviewed_at = datetime.now(UTC)
    claim.review_note = payload.review_note
    await db.commit()
    await db.refresh(claim)

    return ExpenseClaimResponse(
        id=claim.id,
        organization_id=claim.organization_id,
        employee_id=claim.employee_id,
        employee_name=emp_name,
        employee_code=emp_code,
        title=claim.title,
        category=claim.category,
        amount=float(claim.amount),
        currency=claim.currency,
        expense_date=claim.expense_date,
        description=claim.description,
        status=claim.status,
        reviewed_at=claim.reviewed_at,
        review_note=claim.review_note,
        created_at=claim.created_at,
    )


@router.post("/{claim_id}/approve", response_model=ExpenseClaimResponse)
async def approve_expense(
    claim_id: uuid.UUID,
    payload: ExpenseReviewRequest = ExpenseReviewRequest(),
    tenant: TenantContext = Depends(require_permissions("expenses:approve")),
    db: AsyncSession = Depends(get_db),
) -> ExpenseClaimResponse:
    return await _review_claim(db, tenant, claim_id, "approved", payload)


@router.post("/{claim_id}/reject", response_model=ExpenseClaimResponse)
async def reject_expense(
    claim_id: uuid.UUID,
    payload: ExpenseReviewRequest = ExpenseReviewRequest(),
    tenant: TenantContext = Depends(require_permissions("expenses:approve")),
    db: AsyncSession = Depends(get_db),
) -> ExpenseClaimResponse:
    return await _review_claim(db, tenant, claim_id, "rejected", payload)


@router.post("/{claim_id}/cancel", response_model=ExpenseClaimResponse)
async def cancel_expense(
    claim_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permissions("expenses:submit")),
    db: AsyncSession = Depends(get_db),
) -> ExpenseClaimResponse:
    own = await _get_own_employee(db, tenant)
    row = (
        await db.execute(
            select(ExpenseClaim, Employee.full_name, Employee.employee_code)
            .join(Employee, Employee.id == ExpenseClaim.employee_id)
            .where(
                ExpenseClaim.id == claim_id,
                ExpenseClaim.organization_id == tenant.organization_id,
            )
        )
    ).first()
    if row is None:
        raise AppException(
            code="EXPENSE_NOT_FOUND",
            message="Expense claim not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    claim, emp_name, emp_code = row
    if not _can_read_all(tenant) and (own is None or claim.employee_id != own.id):
        raise AppException(
            code="PERMISSION_DENIED",
            message="You can only cancel your own expense claims.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    if claim.status != "pending":
        raise AppException(
            code="INVALID_EXPENSE_STATUS",
            message="Only pending expense claims can be cancelled.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    claim.status = "cancelled"
    await db.commit()
    await db.refresh(claim)

    return ExpenseClaimResponse(
        id=claim.id,
        organization_id=claim.organization_id,
        employee_id=claim.employee_id,
        employee_name=emp_name,
        employee_code=emp_code,
        title=claim.title,
        category=claim.category,
        amount=float(claim.amount),
        currency=claim.currency,
        expense_date=claim.expense_date,
        description=claim.description,
        status=claim.status,
        reviewed_at=claim.reviewed_at,
        review_note=claim.review_note,
        created_at=claim.created_at,
    )
