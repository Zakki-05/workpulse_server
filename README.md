# WorkPulse Server (`workpulse_server`)

Backend API and background worker service for **WorkPulse** — a multi-tenant Employee Time Tracking & Workforce Management SaaS platform.

## Tech Stack

- **Framework**: Python 3.12+, FastAPI, Pydantic v2
- **Database & ORM**: PostgreSQL 16, SQLAlchemy 2.0 (async), Alembic
- **Cache & Async Jobs**: Redis 7, Celery (worker & beat), WebSockets
- **Security**: Argon2id password hashing, JWT access tokens, rotating refresh tokens with reuse detection, Permission-Based Access Control (PBAC), multi-tenant isolation (`X-Organization-ID`)
- **Exports & Integrations**: OpenPyXL (Excel), ReportLab (PDF), Haversine geofencing

## Implemented Modules (`app/modules/`)

1. `auth` — Registration, login, rotating refresh tokens, logout, email verification, password reset, sessions, RBAC seeding, audit logs
2. `organizations` — Organization profile, timezone, working days/hours, attendance/break/overtime/geofence policies, holiday calendars, super-admin lifecycle
3. `employees` — Departments, teams, office locations, employee CRUD, auto-generated `EMP-XXXX` codes, bulk CSV import
4. `attendance` — Clock-in/out, breaks, geofence validation, impossible-travel flagging, late/early detection, corrections with immutable `attendance_events`
5. `time_tracking` — Server-side live work/break timers, daily/weekly/monthly summaries, overtime & billable hours
6. `shifts` — Recurring, rotational, and overnight shift templates, assignments, calendar expansion, shift change requests
7. `leaves` — Leave categories, annual balance ledgers, holiday/weekend-aware leave calculation, manager-scoped approval workflows
8. `timesheets`, `reports`, `notifications` — Scaffolded for Phase 6

## Local Setup

```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# Linux/macOS:
# source .venv/bin/activate

pip install -r requirements.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

API docs are available at `http://localhost:8000/api/docs`.

## Database Migrations

```bash
alembic upgrade head
```

## Linting & Tests

```bash
ruff check app tests
pytest tests/unit
```
