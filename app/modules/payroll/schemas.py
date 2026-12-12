import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class SalaryStructureUpsertRequest(BaseModel):
    employee_id: uuid.UUID
    currency: str = Field(default="USD", min_length=3, max_length=8)
    base_salary: float = Field(gt=0)
    allowances: float = Field(default=0, ge=0)
    deductions: float = Field(default=0, ge=0)
    tax_rate_percent: float = Field(default=0, ge=0, le=60)
    effective_from: date
    pay_frequency: Literal["monthly", "biweekly", "weekly"] = "monthly"


class SalaryStructureResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    employee_id: uuid.UUID
    employee_name: str | None = None
    employee_code: str | None = None
    currency: str
    base_salary: float
    allowances: float
    deductions: float
    tax_rate_percent: float
    effective_from: date
    pay_frequency: str
    created_at: datetime
    updated_at: datetime


class PayrollRunCreateRequest(BaseModel):
    title: str = Field(min_length=2, max_length=150)
    period_start: date
    period_end: date
    currency: str = Field(default="USD", min_length=3, max_length=8)
    notes: str | None = None


class PayrollRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    title: str
    period_start: date
    period_end: date
    status: str
    currency: str
    employee_count: int
    total_gross: float
    total_deductions: float
    total_net: float
    processed_at: datetime | None
    notes: str | None
    created_at: datetime


class PayslipResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    payroll_run_id: uuid.UUID
    employee_id: uuid.UUID
    employee_name: str | None = None
    employee_code: str | None = None
    run_title: str | None = None
    currency: str
    base_salary: float
    allowances: float
    gross_pay: float
    deductions: float
    tax_amount: float
    net_pay: float
    status: str
    paid_at: datetime | None
    created_at: datetime
