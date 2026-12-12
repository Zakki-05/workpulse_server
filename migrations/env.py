import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from app.core.config import get_settings
from app.database.base import Base

# Import all models so Alembic autogenerate discovers them
from app.modules.attendance.models import (  # noqa: F401
    AttendanceEvent,
    AttendanceRecord,
    BreakRecord,
)
from app.modules.auth.models import (  # noqa: F401
    AuditLog,
    OrganizationMember,
    Permission,
    RefreshToken,
    Role,
    RolePermission,
    User,
    VerificationToken,
)
from app.modules.employees.models import (  # noqa: F401
    Department,
    Employee,
    OfficeLocation,
    Team,
)
from app.modules.expenses.models import ExpenseClaim  # noqa: F401
from app.modules.leaves.models import (  # noqa: F401
    LeaveBalance,
    LeaveRequest,
    LeaveType,
)
from app.modules.notifications.models import (  # noqa: F401
    Notification,
    NotificationPreference,
)
from app.modules.organizations.models import (  # noqa: F401
    Holiday,
    Organization,
    Subscription,
)
from app.modules.payroll.models import (  # noqa: F401
    PayrollRun,
    Payslip,
    SalaryStructure,
)
from app.modules.shifts.models import (  # noqa: F401
    Shift,
    ShiftAssignment,
    ShiftChangeRequest,
)
from app.modules.timesheets.models import Timesheet, TimesheetEntry  # noqa: F401

config = context.config
settings = get_settings()
migration_url = settings.DATABASE_URL_SYNC or settings.DATABASE_URL
config.set_main_option("sqlalchemy.url", migration_url)

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    url = config.get_main_option("sqlalchemy.url") or ""
    if "+asyncpg" in url or "+psycopg" in url and "psycopg2" not in url:
        asyncio.run(run_async_migrations())
    else:
        connectable = engine_from_config(
            config.get_section(config.config_ini_section, {}),
            prefix="sqlalchemy.",
            poolclass=pool.NullPool,
        )
        with connectable.connect() as connection:
            do_run_migrations(connection)


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
