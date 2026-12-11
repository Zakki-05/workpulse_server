"""Add subscriptions and facial_verification_consents.

Revision ID: 0006_subs_and_biometrics
Revises: 0005_timesheets_notifs
Create Date: 2026-12-11 21:45:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_subs_and_biometrics"
down_revision: str | Sequence[str] | None = "0005_timesheets_notifs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "subscriptions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("plan", sa.String(length=32), nullable=False, server_default="free"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
        sa.Column("max_employees", sa.Integer(), nullable=False, server_default="10"),
        sa.Column("geofencing_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "facial_verification_enabled", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column(
            "advanced_analytics_enabled", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column("current_period_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("organization_id", name="uq_subscriptions_organization_id"),
    )
    op.create_index("ix_subscriptions_organization_id", "subscriptions", ["organization_id"])


def downgrade() -> None:
    op.drop_table("subscriptions")
