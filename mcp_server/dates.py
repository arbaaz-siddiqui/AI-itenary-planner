"""Date formatting utilities. APIs use a mix of formats."""
from datetime import datetime, timedelta, date


def to_dd_mm_yyyy(iso_date: str) -> str:
    """'2026-07-10' -> '10-07-2026' (used by Flight + Visa APIs)."""
    if not iso_date:
        return ""
    try:
        d = datetime.strptime(iso_date, "%Y-%m-%d")
        return d.strftime("%d-%m-%Y")
    except ValueError:
        return iso_date


def to_mm_dd_yyyy(iso_date: str) -> str:
    """'2026-07-10' -> '07-10-2026' (used by Hotel API)."""
    if not iso_date:
        return ""
    try:
        d = datetime.strptime(iso_date, "%Y-%m-%d")
        return d.strftime("%m-%d-%Y")
    except ValueError:
        return iso_date


def parse_iso(iso_date: str) -> datetime:
    return datetime.strptime(iso_date, "%Y-%m-%d")


def nights_between(check_in: str, check_out: str) -> int:
    try:
        a = parse_iso(check_in)
        b = parse_iso(check_out)
        return max(0, (b - a).days)
    except ValueError:
        return 0


def add_days(iso_date: str, days: int) -> str:
    d = parse_iso(iso_date)
    return (d + timedelta(days=days)).strftime("%Y-%m-%d")


def validate_future_date(iso_date: str, field_name: str = "date") -> str | None:
    """Return an error string if iso_date is in the past, else None."""
    if not iso_date:
        return None
    try:
        d = datetime.strptime(iso_date, "%Y-%m-%d").date()
    except ValueError:
        return f"Invalid date format for {field_name}: '{iso_date}'. Use YYYY-MM-DD."
    today = date.today()
    if d < today:
        days_past = (today - d).days
        suggested = d.replace(year=d.year + 1)
        return (
            f"{field_name}='{iso_date}' is {days_past} day{'s' if days_past != 1 else ''} in the past. "
            f"Today is {today.isoformat()}. Travel APIs only return results for future dates. "
            f"Did you mean {suggested.isoformat()}?"
        )
    return None
