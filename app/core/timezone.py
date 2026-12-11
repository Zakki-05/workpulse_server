from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo


def get_org_zone(tz_name: str) -> ZoneInfo:
    """Return ZoneInfo for an organization timezone, falling back to UTC."""
    try:
        return ZoneInfo(tz_name)
    except Exception:
        return ZoneInfo("UTC")


def to_org_local(dt: datetime, tz_name: str) -> datetime:
    """Project a UTC-aware datetime into the organization's local timezone."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(get_org_zone(tz_name))


def org_local_date(dt: datetime, tz_name: str) -> date:
    """Return the calendar date in the organization's timezone."""
    return to_org_local(dt, tz_name).date()


def parse_hhmm(hhmm: str) -> time:
    """Parse 'HH:MM' into a naive time object."""
    hour_str, minute_str = hhmm.split(":", 1)
    return time(hour=int(hour_str), minute=int(minute_str))


def org_local_datetime(work_date: date, hhmm: str, tz_name: str) -> datetime:
    """Combine a local work_date and 'HH:MM' into a timezone-aware UTC datetime."""
    local_dt = datetime.combine(work_date, parse_hhmm(hhmm), tzinfo=get_org_zone(tz_name))
    return local_dt.astimezone(UTC)
