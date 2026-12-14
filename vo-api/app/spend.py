"""The spend caps and the cost ledger (SOW S15: "spend caps per department"; risk table: "Per-department caps ... usage dashboards").

Two caps, in Saudi riyals of model usage (app/config.py). The ledger keeps what Anthropic bills, exact micro-dollars; a cap in riyals is turned
into micro-dollars at the riyal's fixed rate (app/chat/prices.py, SAR_PER_USD) and the summary is given in riyals:
  * a monthly cap per department (the SOW's cap);
  * an office-wide daily cap, a guard against a runaway loop (decided 2026-12-14).
Days and months are those of VO_SYNC_TZ (Asia/Riyadh): the caps reset at local midnight and on the 1st.

How it is enforced: before a question, the room left under both caps is read from the ledger; none left = the question is refused before any
paid call (HTTP 429). During a question, the agent stops before its next model call once the question's own cost reaches that room. So a cap can
be passed by at most one model call (and by two questions started at the same moment); it is a cap on spend, not an exact meter.
The ledger holds counts and money only, never content.
"""

import datetime as dt
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.chat.prices import PRICES_AS_OF, SAR_PER_USD, cost_micros, sar, sar_to_micros
from app.config import Settings
from app.models import CostEntry, User, as_utc

@dataclass(frozen=True)
class Block:
    cap: str  # "department_monthly" | "office_daily"
    department: str | None
    resets_at: dt.datetime  # UTC


def department_cap(settings: Settings, department: str) -> float:
    """The department's monthly cap in riyals."""
    return settings.spend_department_monthly_sar.get(department, settings.spend_default_monthly_sar)


def local_day(now: dt.datetime, tz: str) -> tuple[dt.datetime, dt.datetime]:
    """[start, end) of the local day that holds `now`, in UTC."""
    zone = ZoneInfo(tz)
    d = now.astimezone(zone).date()
    start = dt.datetime.combine(d, dt.time(), zone)
    end = dt.datetime.combine(d + dt.timedelta(days=1), dt.time(), zone)
    return start.astimezone(dt.UTC), end.astimezone(dt.UTC)


def local_month(now: dt.datetime, tz: str) -> tuple[dt.datetime, dt.datetime]:
    """[start, end) of the local month that holds `now`, in UTC."""
    zone = ZoneInfo(tz)
    d = now.astimezone(zone).date().replace(day=1)
    nxt = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    return dt.datetime.combine(d, dt.time(), zone).astimezone(dt.UTC), dt.datetime.combine(nxt, dt.time(), zone).astimezone(dt.UTC)


async def spent(session: AsyncSession, since: dt.datetime, until: dt.datetime, department: str | None = None) -> int:
    q = select(func.coalesce(func.sum(CostEntry.cost_micros), 0)).where(CostEntry.at >= since, CostEntry.at < until)
    if department is not None:
        q = q.where(CostEntry.department == department)
    return int((await session.execute(q)).scalar_one())


async def headroom(session: AsyncSession, settings: Settings, department: str, now: dt.datetime) -> tuple[int, Block | None]:
    """Micro-dollars left before the first cap, and the cap already reached (none while there is room). When both are reached, the one that
    resets later is named, since that is when asking works again."""
    month_start, month_end = local_month(now, settings.sync_tz)
    day_start, day_end = local_day(now, settings.sync_tz)
    dept_left = sar_to_micros(department_cap(settings, department)) - await spent(session, month_start, month_end, department)
    day_left = sar_to_micros(settings.spend_office_daily_sar) - await spent(session, day_start, day_end)
    if dept_left <= 0:
        return 0, Block("department_monthly", department, month_end)
    if day_left <= 0:
        return 0, Block("office_daily", None, day_end)
    return min(dept_left, day_left), None


def record(session: AsyncSession, *, user_id, department: str, purpose: str, model: str, usage: dict[str, int], calls: int, ok: bool,
           ref: str | None = None, at: dt.datetime | None = None) -> CostEntry:
    row = CostEntry(user_id=user_id, department=department, purpose=purpose, model=model, calls=calls,
                    input_tokens=usage.get("input_tokens", 0), output_tokens=usage.get("output_tokens", 0),
                    cache_write_tokens=usage.get("cache_creation_input_tokens", 0), cache_read_tokens=usage.get("cache_read_input_tokens", 0),
                    cost_micros=cost_micros(model, usage), ok=ok, ref=ref)
    if at is not None:
        row.at = at
    session.add(row)
    return row


def _pct(spent_micros: int, cap_micros: int) -> float | None:
    return None if cap_micros <= 0 else round(100 * spent_micros / cap_micros, 1)


async def summary(session: AsyncSession, settings: Settings, now: dt.datetime) -> dict:
    """What the control tower shows: this month per department against its cap, today against the daily cap, by model and by person, and each
    day of the month. Read in one pass over this month's rows (a month holds a few thousand at most)."""
    tz = settings.sync_tz
    month_start, month_end = local_month(now, tz)
    day_start, day_end = local_day(now, tz)
    rows = (await session.execute(
        select(CostEntry.at, CostEntry.user_id, CostEntry.department, CostEntry.model, CostEntry.cost_micros, CostEntry.ok,
               CostEntry.input_tokens, CostEntry.output_tokens)
        .where(CostEntry.at >= month_start, CostEntry.at < month_end))).all()
    zone = ZoneInfo(tz)
    month_total = today_total = 0
    by_dept: dict[str, list[int]] = {d: [0, 0] for d in settings.spend_department_monthly_sar}
    by_model: dict[str, list[int]] = {}
    by_user: dict[object, list[int]] = {}
    by_day: dict[dt.date, int] = {}
    failed = 0
    for at, user_id, dept, model, micros, ok, tin, tout in rows:
        at = as_utc(at)
        month_total += micros
        if day_start <= at < day_end:
            today_total += micros
        by_dept.setdefault(dept, [0, 0])
        by_dept[dept][0] += micros
        by_dept[dept][1] += 1
        m = by_model.setdefault(model, [0, 0, 0, 0])
        m[0] += micros
        m[1] += 1
        m[2] += tin
        m[3] += tout
        if user_id is not None:
            u = by_user.setdefault(user_id, [0, 0])
            u[0] += micros
            u[1] += 1
        local = at.astimezone(zone).date()
        by_day[local] = by_day.get(local, 0) + micros
        failed += 0 if ok else 1

    names = {}
    if by_user:
        names = {i: n for i, n in (await session.execute(select(User.id, User.full_name).where(User.id.in_(list(by_user))))).all()}

    first = month_start.astimezone(zone).date()
    today = now.astimezone(zone).date()
    days = [first + dt.timedelta(days=i) for i in range((today - first).days + 1)]
    daily_cap = sar_to_micros(settings.spend_office_daily_sar)

    departments = []
    for dept, (micros, calls) in sorted(by_dept.items(), key=lambda kv: (-kv[1][0], kv[0])):
        cap_sar = department_cap(settings, dept)
        cap = sar_to_micros(cap_sar)
        departments.append({"department": dept, "cap": cap_sar, "spent": sar(micros), "percent": _pct(micros, cap), "calls": calls,
                            "blocked": micros >= cap})
    return {
        "currency": "SAR",
        "billed_in": "USD",  # what Anthropic bills in; every amount here is converted at sar_per_usd
        "sar_per_usd": float(SAR_PER_USD),
        "tz": tz,
        "prices_as_of": PRICES_AS_OF,
        "month": {"start": month_start, "end": month_end, "spent": sar(month_total), "calls": len(rows), "failed": failed},
        "today": {"spent": sar(today_total), "cap": settings.spend_office_daily_sar, "percent": _pct(today_total, daily_cap),
                  "blocked": today_total >= daily_cap, "resets_at": day_end},
        "departments": departments,
        "models": [{"model": k, "spent": sar(v[0]), "calls": v[1], "input_tokens": v[2], "output_tokens": v[3]}
                   for k, v in sorted(by_model.items(), key=lambda kv: -kv[1][0])],
        "people": [{"user_id": k, "name": names.get(k, ""), "spent": sar(v[0]), "calls": v[1]}
                   for k, v in sorted(by_user.items(), key=lambda kv: -kv[1][0])],
        "days": [{"date": d.isoformat(), "spent": sar(by_day.get(d, 0))} for d in days],
    }
