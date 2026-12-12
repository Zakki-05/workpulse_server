import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class ExpenseClaimCreateRequest(BaseModel):
    title: str = Field(min_length=2, max_length=180)
    category: str = Field(default="general", min_length=2, max_length=64)
    amount: float = Field(gt=0)
    currency: str = Field(default="USD", min_length=3, max_length=8)
    expense_date: date
    description: str | None = None


class ExpenseReviewRequest(BaseModel):
    review_note: str | None = Field(default=None, max_length=255)


class ExpenseClaimResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    employee_id: uuid.UUID
    employee_name: str | None = None
    employee_code: str | None = None
    title: str
    category: str
    amount: float
    currency: str
    expense_date: date
    description: str | None
    status: str
    reviewed_at: datetime | None
    review_note: str | None
    created_at: datetime
