import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    user_id: uuid.UUID
    category: str
    title: str
    message: str
    is_read: bool
    read_at: datetime | None = None
    payload: dict[str, Any]
    created_at: datetime


class NotificationPreferenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    in_app_enabled: bool
    email_enabled: bool
    attendance_reminders: bool
    leave_alerts: bool
    timesheet_alerts: bool
    shift_alerts: bool


class NotificationPreferenceUpdateRequest(BaseModel):
    in_app_enabled: bool | None = None
    email_enabled: bool | None = None
    attendance_reminders: bool | None = None
    leave_alerts: bool | None = None
    timesheet_alerts: bool | None = None
    shift_alerts: bool | None = None
