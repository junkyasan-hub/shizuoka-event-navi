"""Structured availability for an event with a verified finite date range."""
import datetime as dt
import re

KEYS = frozenset(("closed_weekdays", "closed_dates", "open_dates"))
DAY = dt.timedelta(days=1)


def event_day(value):
    if not isinstance(value, str) or not re.fullmatch(r"20\d{2}-\d{2}-\d{2}", value):
        raise ValueError("Expected an explicit YYYY-MM-DD date")
    return dt.date.fromisoformat(value)


def normalize_schedule(schedule, start_iso, end_iso):
    start, end = event_day(start_iso), event_day(end_iso)
    if not 0 <= (end - start).days <= 3660:
        raise ValueError("Expected a finite event range of up to 3661 days")
    if not isinstance(schedule, dict) or not schedule or set(schedule) - KEYS:
        raise ValueError("Unknown or empty schedule")
    days = schedule.get("closed_weekdays", [])
    if not isinstance(days, list) or any(type(d) is not int or not 1 <= d <= 7 for d in days):
        raise ValueError("ISO weekdays must be integers 1 (Monday) through 7 (Sunday)")
    result = {"closed_weekdays": sorted(set(days))}
    for key in ("closed_dates", "open_dates"):
        vals = schedule.get(key, [])
        if not isinstance(vals, list):
            raise ValueError(f"{key} must be a list")
        dates = {event_day(v) for v in vals}
        if any(d < start or d > end for d in dates):
            raise ValueError("A schedule exception falls outside the event dates")
        result[key] = [d.isoformat() for d in sorted(dates)]
    if set(result["closed_dates"]) & set(result["open_dates"]):
        raise ValueError("A date is marked both open and closed")
    return result


def open_periods(schedule, start_iso, end_iso):
    """Return inclusive open intervals; special openings override the weekly closure."""
    rules = normalize_schedule(schedule, start_iso, end_iso)
    closed, opened = (set(rules[k]) for k in ("closed_dates", "open_dates"))
    weekdays = set(rules["closed_weekdays"])
    start, end = event_day(start_iso), event_day(end_iso)
    periods = []
    open_from = None
    day = start
    while day <= end:
        iso = day.isoformat()
        is_open = iso in opened or (iso not in closed and day.isoweekday() not in weekdays)
        if is_open and open_from is None:
            open_from = iso
        elif not is_open and open_from is not None:
            periods.append([open_from, (day - DAY).isoformat()])
            open_from = None
        day += DAY
    if open_from is not None:
        periods.append([open_from, end_iso])
    return periods
