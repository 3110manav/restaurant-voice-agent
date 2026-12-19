"""When a menu category is served: breakfast only in the morning, lunch from noon, as Petpooja's item timings do for a
POS restaurant. Set per category by the owner (menu_categories.serve_times, migration 030); no times = all day.

Nothing switches dishes on and off on a schedule: the time is checked when the agent reads the menu, in India time,
so there is no daily job that can fail and the owner's stock switch stays untouched.

A window is {"from": "07:00", "to": "11:30", "days": [0, ..., 6]} (0 = Monday, no "days" = every day). One running
past midnight ("22:00" to "02:00") belongs to the day it starts on.
"""
import re
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
_HHMM = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MAX_WINDOWS = 4


class BadTimes(ValueError):
    """The owner's times can't be saved; the message says why."""


def _clock(value: str) -> time:
    m = _HHMM.match(value or "")
    if not m:
        raise BadTimes(f"'{value}' isn't a time like 07:30")
    return time(int(m.group(1)), int(m.group(2)))


def clean(windows) -> list[dict]:
    """The owner's windows, checked and in a fixed shape, or BadTimes."""
    if not windows:
        return []
    if not isinstance(windows, list) or len(windows) > MAX_WINDOWS:
        raise BadTimes(f"Give at most {MAX_WINDOWS} time windows")
    out = []
    for w in windows:
        if not isinstance(w, dict):
            raise BadTimes("Each window needs a from and a to time")
        start, end = _clock(w.get("from")), _clock(w.get("to"))
        if start == end:
            raise BadTimes("A window can't start and end at the same time")
        days = sorted({int(d) for d in (w.get("days") or [])})
        if any(not 0 <= d <= 6 for d in days):
            raise BadTimes("Days are 0 (Monday) to 6 (Sunday)")
        window = {"from": start.strftime("%H:%M"), "to": end.strftime("%H:%M")}
        if days and len(days) < 7:
            window["days"] = days
        out.append(window)
    return out


def _in(window: dict, now: datetime) -> bool:
    start, end = _clock(window["from"]), _clock(window["to"])
    days = window.get("days")
    clock = now.time()
    if start < end:
        return (not days or now.weekday() in days) and start <= clock < end
    # past midnight: tonight's part belongs to today, the early hours to yesterday
    if clock >= start:
        return not days or now.weekday() in days
    if clock < end:
        return not days or (now - timedelta(days=1)).weekday() in days
    return False


def served_now(windows, now: datetime | None = None) -> bool:
    """True when there are no windows (all day) or `now` (India time) falls in one."""
    if not windows:
        return True
    now = (now or datetime.now(IST)).astimezone(IST)
    try:
        return any(_in(w, now) for w in windows)
    except (BadTimes, KeyError, TypeError):
        return True  # a broken row never hides a dish


def _ampm(value: str) -> str:
    t = _clock(value)
    hour = t.hour % 12 or 12
    return f"{hour}{':%02d' % t.minute if t.minute else ''} {'am' if t.hour < 12 else 'pm'}"


def _days(days: list[int] | None) -> str:
    if not days:
        return ""
    if days == list(range(min(days), max(days) + 1)) and len(days) > 2:
        return f" {_DAYS[days[0]]}-{_DAYS[days[-1]]}"
    return " " + ", ".join(_DAYS[d] for d in days)


def describe(windows) -> str:
    """How the agent says it: "7 am to 11:30 am", "12 pm to 3:30 pm and 7 pm to 11 pm Sat-Sun"."""
    try:
        return " and ".join(f"{_ampm(w['from'])} to {_ampm(w['to'])}{_days(w.get('days'))}" for w in windows or [])
    except (BadTimes, KeyError, TypeError):
        return ""
