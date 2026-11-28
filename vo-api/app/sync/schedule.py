"""When does the worker start a run? A pure function, so the rules can be tested without waiting (design section 2).

Order of the rules:
  1. an ICX admin asked ("Sync now")                       -> that run, now
  2. no run has ever happened                              -> nothing, unless auto_bootstrap (the first load is a decision)
  3. the last run failed less than `retry_minutes` ago     -> nothing (do not hammer a source that is down)
  4. no full load has ever succeeded                       -> full (a light run has nothing to build on: moves point at
                                                              accounts and journals that were never loaded)
  5. the nightly full pass is due (inside its window)      -> full
  6. `light_minutes` have passed since the last run began  -> light (or the retry gap after a failed light run)
"""

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class ScheduleConfig:
    light_minutes: int = 20
    full_at: time = time(2, 0)
    tz: str = "Asia/Riyadh"
    full_window_hours: int = 6
    retry_minutes: int = 10
    auto_bootstrap: bool = False


@dataclass(frozen=True)
class RunFacts:
    """What the worker read from sync_runs (light, full and bootstrap runs only)."""

    any_run: bool = False
    last_started: datetime | None = None
    last_failed: bool = False  # the newest run ended `failed`
    last_full_ok_started: datetime | None = None  # newest full or bootstrap run that ended ok or partial


@dataclass(frozen=True)
class Decision:
    kind: str  # light | full | bootstrap
    reason: str  # requested | first_load | nightly | interval


def parse_time(value: str) -> time:
    h, m = value.strip().split(":")
    return time(int(h), int(m))


def last_boundary(now: datetime, full_at: time, tz: str) -> datetime:
    """The most recent moment, at or before `now`, when the nightly pass became due (in the client's time zone)."""
    zone = ZoneInfo(tz)
    local = now.astimezone(zone)
    boundary = local.replace(hour=full_at.hour, minute=full_at.minute, second=0, microsecond=0)
    if boundary > local:
        boundary -= timedelta(days=1)
    return boundary


def decide(now: datetime, facts: RunFacts, cfg: ScheduleConfig, requested_kind: str | None = None) -> Decision | None:
    if requested_kind:
        return Decision(requested_kind, "requested")
    if not facts.any_run:
        return Decision("bootstrap", "first_load") if cfg.auto_bootstrap else None
    last = facts.last_started
    if facts.last_failed and last and now < last + timedelta(minutes=cfg.retry_minutes):
        return None
    if facts.last_full_ok_started is None:
        return Decision("full", "load_incomplete")
    boundary = last_boundary(now, cfg.full_at, cfg.tz)
    in_window = now < boundary + timedelta(hours=cfg.full_window_hours)
    done = facts.last_full_ok_started is not None and facts.last_full_ok_started >= boundary
    if in_window and not done:
        return Decision("full", "nightly")
    if last is None or facts.last_failed or now >= last + timedelta(minutes=cfg.light_minutes):  # a failure retries at the gap
        return Decision("light", "interval")
    return None
