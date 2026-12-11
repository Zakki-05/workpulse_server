import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.employees.models import Department, Employee, OfficeLocation, Team


class EmployeeRepository:
    """Tenant-scoped data-access layer for departments, teams, locations, and employees."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # --- Departments ---
    async def list_departments(self, org_id: uuid.UUID) -> list[Department]:
        stmt = (
            select(Department)
            .where(Department.organization_id == org_id, Department.deleted_at.is_(None))
            .order_by(Department.name.asc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def get_department(self, org_id: uuid.UUID, dept_id: uuid.UUID) -> Department | None:
        stmt = select(Department).where(
            Department.id == dept_id,
            Department.organization_id == org_id,
            Department.deleted_at.is_(None),
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def create_department(self, dept: Department) -> Department:
        self.session.add(dept)
        await self.session.flush()
        return dept

    # --- Teams ---
    async def list_teams(
        self, org_id: uuid.UUID, *, department_id: uuid.UUID | None = None
    ) -> list[Team]:
        stmt = select(Team).where(Team.organization_id == org_id, Team.deleted_at.is_(None))
        if department_id is not None:
            stmt = stmt.where(Team.department_id == department_id)
        stmt = stmt.order_by(Team.name.asc())
        return list((await self.session.execute(stmt)).scalars().all())

    async def get_team(self, org_id: uuid.UUID, team_id: uuid.UUID) -> Team | None:
        stmt = select(Team).where(
            Team.id == team_id,
            Team.organization_id == org_id,
            Team.deleted_at.is_(None),
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def create_team(self, team: Team) -> Team:
        self.session.add(team)
        await self.session.flush()
        return team

    # --- Office Locations ---
    async def list_locations(self, org_id: uuid.UUID) -> list[OfficeLocation]:
        stmt = (
            select(OfficeLocation)
            .where(OfficeLocation.organization_id == org_id, OfficeLocation.deleted_at.is_(None))
            .order_by(OfficeLocation.name.asc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def get_location(
        self, org_id: uuid.UUID, location_id: uuid.UUID
    ) -> OfficeLocation | None:
        stmt = select(OfficeLocation).where(
            OfficeLocation.id == location_id,
            OfficeLocation.organization_id == org_id,
            OfficeLocation.deleted_at.is_(None),
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def create_location(self, location: OfficeLocation) -> OfficeLocation:
        self.session.add(location)
        await self.session.flush()
        return location

    # --- Employees ---
    async def count_employees_for_org(self, org_id: uuid.UUID) -> int:
        stmt = select(func.count(Employee.id)).where(Employee.organization_id == org_id)
        return (await self.session.execute(stmt)).scalar_one()

    async def get_employee(self, org_id: uuid.UUID, employee_id: uuid.UUID) -> Employee | None:
        stmt = select(Employee).where(
            Employee.id == employee_id,
            Employee.organization_id == org_id,
            Employee.deleted_at.is_(None),
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_employee_by_user(self, org_id: uuid.UUID, user_id: uuid.UUID) -> Employee | None:
        stmt = select(Employee).where(
            Employee.user_id == user_id,
            Employee.organization_id == org_id,
            Employee.deleted_at.is_(None),
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_employee_by_email(self, org_id: uuid.UUID, email: str) -> Employee | None:
        stmt = select(Employee).where(
            Employee.email == email.lower(),
            Employee.organization_id == org_id,
            Employee.deleted_at.is_(None),
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_employees(
        self,
        org_id: uuid.UUID,
        *,
        search: str | None = None,
        department_id: uuid.UUID | None = None,
        team_id: uuid.UUID | None = None,
        employment_status: str | None = None,
        manager_id: uuid.UUID | None = None,
        offset: int = 0,
        limit: int = 20,
    ) -> tuple[list[Employee], int]:
        base = select(Employee).where(
            Employee.organization_id == org_id,
            Employee.deleted_at.is_(None),
        )
        if search:
            pattern = f"%{search.strip()}%"
            base = base.where(
                or_(
                    Employee.full_name.ilike(pattern),
                    Employee.email.ilike(pattern),
                    Employee.employee_code.ilike(pattern),
                )
            )
        if department_id is not None:
            base = base.where(Employee.department_id == department_id)
        if team_id is not None:
            base = base.where(Employee.team_id == team_id)
        if employment_status is not None:
            base = base.where(Employee.employment_status == employment_status)
        if manager_id is not None:
            base = base.where(Employee.manager_id == manager_id)

        total = (
            await self.session.execute(select(func.count()).select_from(base.subquery()))
        ).scalar_one()
        items = list(
            (
                await self.session.execute(
                    base.order_by(Employee.created_at.desc()).offset(offset).limit(limit)
                )
            )
            .scalars()
            .all()
        )
        return items, total

    async def create_employee(self, employee: Employee) -> Employee:
        self.session.add(employee)
        await self.session.flush()
        return employee
