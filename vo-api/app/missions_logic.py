"""The rules of a mission (SOW §07), without the web or the database.

Lifecycle: Inbox, Planned, In progress, Waiting on a human, In review, Done; Cancelled closes it without being done. A person may move a mission
to any column (the scope fixes the columns, not which step may follow which). Two rules are the scope's: Done needs the evidence, Cancelled
needs the reason. Blocked is a side state with a reason: the mission keeps its column.

The clock is the scope's escalation ladder: how much of the time between the mission's start and its due date is used (50, 100, 200 percent).
It only colours the card and fills "Needs you": nothing is sent, and nobody is replaced as owner (the scope's 150 percent step is not built)."""

import datetime as dt
from typing import Literal

Status = Literal["inbox", "planned", "in_progress", "waiting", "in_review", "done", "cancelled"]
CLOSED = ("done", "cancelled")
# The 19 rooms of the Office, the same ids as vo-app/lib/officeRooms.ts.
Department = Literal["exec", "sec", "bi", "sales", "care", "coll", "mkt", "content", "proc", "imp", "inv", "del", "acct", "audit", "treas",
                     "hr", "legal", "it", "pmo"]
Clock = Literal["none", "ok", "half", "overdue", "escalated"]

CLOSED_DAYS = 14  # how long a closed mission stays on the board
SOON = dt.timedelta(hours=24)  # a mission of mine due this soon is on my "Needs you"


def clock(status: str, created_at: dt.datetime, due_at: dt.datetime | None, now: dt.datetime) -> Clock:
    if due_at is None or status in CLOSED:
        return "none"
    span = (due_at - created_at).total_seconds()
    if now < due_at:
        return "half" if (now - created_at).total_seconds() >= span / 2 else "ok"
    # a due date already past when the mission was made has no time to double: it is overdue, never "escalated" at once
    return "escalated" if span > 0 and (now - created_at).total_seconds() >= 2 * span else "overdue"


def move_error(to: str, evidence: str | None, reason: str | None) -> str | None:
    """The code of what is missing for this move, or None."""
    if to == "done" and not (evidence or "").strip():
        return "evidence_needed"
    if to == "cancelled" and not (reason or "").strip():
        return "reason_needed"
    return None
