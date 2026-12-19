"""The kinds of routine: who may receive each one, what it may be set to, and what one run of it does (plans/routines-design.md, 2026-12-18).

A kind is code, not data: a new kind is added here with its run function and its tests. Two today: the morning briefing (S4) and the
collections follow-up (S5, app/routines/collections.py: params shown with their source, a shadow/act mode, and an extra check made at
set-up, at approve, at resume and before every run: the collections owner must still be allowed to own missions). Room is left for the old
agent's reports (S7).

A run function gets the run's context and returns what to deliver (one frozen report per recipient) and counts (numbers only). It raises on
failure; the runner then records the error class, never the message. It calls no model, sends nothing outside the app and writes nothing to
Odoo.
"""

import datetime as dt
import math
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.chat.mirror import Mirror
from app.models import Schedule, User
from app.permissions import Capability, Role, capabilities_for
from app.routers.briefing import assemble, read_figures
from app.routines import collections
from app.routines.clock import DEFAULT_WEEKDAYS

MODES = ("shadow", "act")


@dataclass(frozen=True)
class Param:
    """One value of a kind, shown in the form next to its source (where the number comes from: a client's word, a file, an office default)."""

    key: str
    default: Any
    source: str
    type: str = "number"  # number | user (a user id; who qualifies is the kind's own check)
    min: float | None = None
    max: float | None = None
    unit: str | None = None
    required: bool = False
    whole: bool = False  # a number of days or of missions: 2.5 is refused, and the value is kept as a whole number


@dataclass
class RunContext:
    session: AsyncSession  # the run's own transaction: what the kind adds is committed with the delivered reports, or not at all
    schedule: Schedule
    recipients: list[User]  # still active and still holding the kind's audience capability, in the routine's order
    approver: User  # the manager whose approval still holds (checked just before)
    mirror: Mirror
    today: dt.date  # the slot's local date
    now: dt.datetime
    # Reads the pause, the routine's state, the approver and the kind's check again and raises app.routines.RunSkipped when one no longer holds.
    # The runner calls it before committing; a kind that writes something that stays (missions) calls it first (the review, 2026-12-18).
    recheck: Callable[[], Awaitable[None]]


@dataclass(frozen=True)
class Delivery:
    user_id: uuid.UUID
    title: str
    payload: dict


@dataclass
class Outcome:
    deliveries: list[Delivery] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)  # numbers only: they go to the run row and the audit log


@dataclass(frozen=True)
class Kind:
    kind: str
    audience: Capability  # a recipient must hold it, at set-up, at approve and resume, and at every run
    default_title: str
    default_at: str  # "HH:MM", local
    default_weekdays: tuple[int, ...]
    has_mode: bool  # shadow/act: a routine of this kind is created in shadow and a manager switches it to act
    params: tuple[Param, ...]
    run: Callable[[RunContext], Awaitable[Outcome]]
    # An extra condition, checked at approve and resume (a failure is a 422 naming the reason) and before every run (a failure sends the routine
    # back to draft and skips the run with that reason). Returns the reason, or None when all is well.
    check: Callable[[AsyncSession, Schedule], Awaitable[str | None]] | None = None

    def out(self) -> dict:
        """What GET /schedules/kinds says about this kind."""
        return {"kind": self.kind, "audience": self.audience.value, "default_title": self.default_title, "default_at": self.default_at,
                "default_weekdays": list(self.default_weekdays), "has_mode": self.has_mode,
                "params": [{"key": p.key, "type": p.type, "default": p.default, "min": p.min, "max": p.max, "unit": p.unit, "source": p.source,
                            "required": p.required, "whole": p.whole} for p in self.params]}


def clean_params(kind: Kind, given: dict | None) -> dict:
    """The routine's params: the kind's defaults with the given values over them, checked. Raises ValueError (the route answers 422)."""
    given = dict(given or {})
    unknown = sorted(set(given) - {p.key for p in kind.params})
    if unknown:
        raise ValueError(f"unknown parameter: {', '.join(unknown)}")
    out: dict = {}
    for p in kind.params:
        v = given.get(p.key)
        if v is None:  # left out or sent empty: the default (2026-12-18, S5: an empty number box must not store None for 30 days)
            v = p.default
        if v is None:
            if p.required:
                raise ValueError(f"{p.key} is required")
            out[p.key] = None
            continue
        if p.type == "user":
            try:
                v = str(uuid.UUID(str(v)))
            except ValueError:
                raise ValueError(f"{p.key} must be a person") from None
        else:
            # isfinite: JSON NaN passes both "< min" and "> max" (review 2026-12-18); inf would be caught by max, NaN would not.
            if isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(v):
                raise ValueError(f"{p.key} must be a number")
            if p.whole:
                if v != int(v):
                    raise ValueError(f"{p.key} must be a whole number")
                v = int(v)
            if (p.min is not None and v < p.min) or (p.max is not None and v > p.max):
                raise ValueError(f"{p.key} must be between {_plain(p.min)} and {_plain(p.max)}")
        out[p.key] = v
    return out


def _plain(x: float | None) -> str:
    """1 rather than 1.0 in a message."""
    return str(int(x)) if x is not None and x == int(x) else str(x)


# ---- the morning briefing -----------------------------------------------------------------------------------------------


async def _briefing(ctx: RunContext) -> Outcome:
    """The daily executive briefing (app/routers/briefing.py), frozen for each recipient exactly as GET /briefing would answer that person:
    the figures are read once (seven grouped reads), and the findings block is built once per kind of reader. A recipient without
    view_findings gets the counts but not which findings (decisions None), as on the screen."""
    fresh, data = await read_figures(ctx.session, ctx.mirror, ctx.today)
    frozen: dict[bool, dict] = {}
    deliveries = []
    for u in ctx.recipients:
        may_see = Capability.VIEW_FINDINGS in capabilities_for(Role(u.role))
        if may_see not in frozen:
            frozen[may_see] = (await assemble(ctx.session, ctx.today, fresh, data, may_see=may_see)).model_dump(mode="json")
        b = frozen[may_see]
        deliveries.append(Delivery(user_id=u.id, title=f"Morning briefing {b['number']}", payload={"kind": "briefing", "briefing": b}))
    without = sum(1 for u in ctx.recipients if Capability.VIEW_FINDINGS not in capabilities_for(Role(u.role)))
    return Outcome(deliveries=deliveries, counts={"recipients": len(deliveries), "without_findings": without})


BRIEFING = Kind(
    kind="briefing", audience=Capability.VIEW_DASHBOARDS, default_title="Morning briefing",
    # 07:30: the SOW's day plan, "07:30 Executive Office, Morning briefing, Owner · management"
    # (design/Al-Maharat-Virtual-Office-Scope-of-Work_december.html, the day table, line 2510)
    default_at="07:30", default_weekdays=DEFAULT_WEEKDAYS, has_mode=False, params=(), run=_briefing,
)



# ---- the collections follow-up --------------------------------------------------------------------------------------------


async def _collections(ctx: RunContext) -> Outcome:
    """Reads the overdue customers once, decides, makes the missions in act mode (created_by = the approving manager, ctx.approver), and
    delivers the same frozen report to every recipient (app/routines/collections.py)."""
    title, payload, counts = await collections.follow_up(ctx.session, ctx.schedule, ctx.approver, ctx.mirror, ctx.today,
                                                         before_writes=ctx.recheck)
    deliveries = [Delivery(user_id=u.id, title=title, payload=payload) for u in ctx.recipients]
    return Outcome(deliveries=deliveries, counts={"recipients": len(deliveries), **counts})


# Each value with where it comes from, shown in the form next to it. The ranges are office defaults (2026-12-18).
COLLECTIONS_PARAMS = (
    Param("overdue_days", 30, "ops/OPS_commands.md line 12, CMD-04: \"Who is more than 30 days overdue?\", days counted from the due date",
          min=1, max=365, unit="days", whole=True),
    # Dr. Mohamed's words were about reminders and a customer's total balance; applying the figure to the amount overdue is Ilham's decision
    # (the spec-drift review, 2026-12-18: the source line must say both, not credit the client with the narrower rule)
    Param("min_amount_sar", 200, "Dr. Mohamed, 2026-10-14 (payment reminders: nothing sent when the total balance is under 200 SAR); applied "
          "to the amount overdue by Ilham, 2026-10-17", min=0, max=1_000_000, unit="SAR"),
    Param("unmatched_hold_sar", 200, "Ilham, 2026-10-17: when the part overdue more than the limit exceeds the whole open balance by 200 SAR "
          "or more, check for an unmatched payment first", min=0, max=1_000_000, unit="SAR"),
    Param("max_missions", 10, "Office default (2026-12-18)", min=1, max=50, unit="missions", whole=True),
    Param("due_in_days", 2, "Office default (2026-12-18): due at 17:00 office time; a due date on a Friday moves to Saturday", min=1, max=30,
          unit="days", whole=True),
    Param("owner_id", None, "Chosen when the routine is set up: a person who may own missions, checked again at approve and before every run",
          type="user", required=True),
)

COLLECTIONS = Kind(
    kind=collections.KIND, audience=Capability.VIEW_DASHBOARDS, default_title="Collections follow-up",
    # 09:30: the SOW's day plan, "09:30 Collections, Due-today and overdue sweep"
    # (design/Al-Maharat-Virtual-Office-Scope-of-Work_december.html, the day table, line 2510)
    default_at="09:30", default_weekdays=DEFAULT_WEEKDAYS, has_mode=True, params=COLLECTIONS_PARAMS, run=_collections,
    check=collections.owner_problem,
)

KINDS: dict[str, Kind] = {k.kind: k for k in (BRIEFING, COLLECTIONS)}
