"""When is a routine due? Pure functions of (now, the routine's weekdays, local time and zone, active_since), so the rules are tested without
waiting (the same approach as the sync worker's app/sync/schedule.py, whose parse_time and last_boundary are reused here).

The rules (plans/routines-design.md, "API and data contract", 2026-12-18):
  * a slot is the routine's local time (at_local, "HH:MM") on one of its weekdays (Python numbers, Mon=0 ... Sun=6), in its time zone;
  * only the newest slot at or before now matters: a runner that was down for days does not run a pile of old reports when it comes back;
  * a slot before active_since (the moment of approve or resume) never runs and is not recorded, so approving at 11:00 does not fire the 07:30
    slot of the same day;
  * a slot found up to 6 hours late still runs (a deploy, a restart); found later it is recorded as skipped "missed" and not run. The runner's
    unique slot key makes that record once.
"""

import datetime as dt
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from app.sync.schedule import last_boundary, parse_time

CATCH_UP = dt.timedelta(hours=6)
# Saturday to Thursday, the client's working week (contract decision, 2026-12-18). Friday (4) may be chosen, it is not a default.
DEFAULT_WEEKDAYS: tuple[int, ...] = (5, 6, 0, 1, 2, 3)
# [0-9], not \d: \d also matches Arabic-Indic digits ("0٧:30" passed, review 2026-12-18).
AT_LOCAL_PATTERN = r"^([01][0-9]|2[0-3]):[0-5][0-9]$"


@dataclass(frozen=True)
class Slot:
    at: dt.datetime  # UTC
    missed: bool  # found more than CATCH_UP late: recorded as skipped, never run


def last_slot(now: dt.datetime, weekdays, at_local: str, tz: str) -> dt.datetime | None:
    """The newest slot at or before `now`, in UTC; None when no weekday is set."""
    days = set(weekdays)
    local = last_boundary(now, parse_time(at_local), tz)  # today's time, or yesterday's when today's is still ahead
    for _ in range(7):
        if local.weekday() in days:
            return local.astimezone(dt.UTC)
        local -= dt.timedelta(days=1)  # wall-clock arithmetic in the zone: stays at the same local time
    return None


def due_slot(now: dt.datetime, *, weekdays, at_local: str, tz: str, active_since: dt.datetime | None) -> Slot | None:
    """The slot the runner should claim now, or None. A routine without active_since was never approved: nothing is due."""
    at = last_slot(now, weekdays, at_local, tz)
    if at is None or active_since is None or at < active_since:
        return None
    return Slot(at=at, missed=now - at > CATCH_UP)


def next_slot(now: dt.datetime, *, weekdays, at_local: str, tz: str, active_since: dt.datetime | None = None) -> dt.datetime | None:
    """The first slot after `now` that will run (for "next run" on the screen), in UTC; None when no weekday is set."""
    days, at_time, zone = set(weekdays), parse_time(at_local), ZoneInfo(tz)
    day = now.astimezone(zone).date()
    for ahead in range(8):
        d = day + dt.timedelta(days=ahead)
        if d.weekday() not in days:
            continue
        at = dt.datetime.combine(d, at_time, tzinfo=zone).astimezone(dt.UTC)
        if at > now and (active_since is None or at >= active_since):
            return at
    return None
