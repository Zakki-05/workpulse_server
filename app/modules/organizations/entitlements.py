from dataclasses import dataclass

from fastapi import status

from app.core.exceptions import AppException


@dataclass(frozen=True, slots=True)
class PlanEntitlements:
    plan: str
    max_employees: int
    geofencing_enabled: bool
    facial_verification_enabled: bool
    advanced_analytics_enabled: bool


PLAN_ENTITLEMENTS: dict[str, PlanEntitlements] = {
    "free": PlanEntitlements("free", 10, True, False, False),
    "starter": PlanEntitlements("starter", 50, True, False, False),
    "professional": PlanEntitlements("professional", 250, True, True, True),
    "enterprise": PlanEntitlements("enterprise", 10_000, True, True, True),
}


def get_plan_entitlements(plan: str) -> PlanEntitlements:
    ent = PLAN_ENTITLEMENTS.get(plan.lower())
    if ent is None:
        raise AppException(
            code="INVALID_SUBSCRIPTION_PLAN",
            message=f"Unsupported subscription plan: {plan}",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    return ent


def assert_employee_seat_available(current_count: int, max_employees: int) -> None:
    if current_count >= max_employees:
        raise AppException(
            code="PLAN_SEAT_LIMIT_REACHED",
            message=f"Organization has reached its plan limit of {max_employees} employees.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
