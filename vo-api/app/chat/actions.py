"""Chat actions with a confirm step (plans/chat-actions-design.md, 2026-12-18). The chat may PROPOSE a mission or a reminder when the person
asks for a task, a follow-up or a reminder. A proposal is a chat_actions row shown as a card; only the person's Confirm makes the mission or
the reminder (app/routers/chat.py, through app/missions_service.py, the code of POST /missions and POST /reminders). Nothing here writes to
Odoo, sends anything or approves money.

Who gets which tool is code, not the prompt: propose_mission needs work_missions, propose_reminder needs view_missions. A tool that was not
offered is refused like an unknown metric even when the model names it (app/chat/agent.py).

Defaults decided where nothing says (2026-12-18, the contract's "Defaults"):
  * the owner is found among active people who may work missions, by part of the full name or of the email's local part, any case. Several
    matches: the model is told their full names (never emails) and asks which; none: an error; no owner given: the person asking. Added here:
    one full name equal to what was typed wins over partial matches ("Ahmed Ali" when "Ahmed Ali Saleh" also exists);
  * dates and times are the office's local time (Settings.sync_tz, Asia/Riyadh); a date alone means 17:00 for a mission and 09:00 for a
    reminder; a time already past is refused;
  * a proposal expires 7 days after it was made; at most 3 proposals per question (a guard against a model that loops).

Added after the review of 2026-12-18:
  * the same proposal twice is one card. The model sees only the words of earlier answers, not their cards, so a person who types "yes, do
    it" instead of tapping Confirm makes it propose the same thing again. A proposal equal to one still open in the same conversation (or
    earlier in the same question) is not saved again: the model is told the card is already on the screen;
  * Arabic names are matched with the usual spelling variants folded (alef with hamza or madda, alef maqsura and yeh, teh marbuta and heh,
    tatweel, short vowels), so "احمد" finds "أحمد علي"; Arabic-Indic digits in a date are read as digits.
"""

import datetime as dt
import re
import uuid
from dataclasses import dataclass, field
from typing import Any, get_args
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.chat.metrics import MetricError
from app.missions_logic import Department
from app.models import ChatAction, User, as_utc, utcnow
from app.permissions import ROLE_CAPABILITIES, Capability, Role

EXPIRES = dt.timedelta(days=7)
MAX_PER_QUESTION = 3
KINDS = ("mission", "reminder")
STATES = ("proposed", "confirmed", "dismissed", "expired", "failed")
TOOL_KIND = {"propose_mission": "mission", "propose_reminder": "reminder"}
NEEDS = {"mission": Capability.WORK_MISSIONS, "reminder": Capability.VIEW_MISSIONS}
DEFAULT_TIME = {"mission": dt.time(17, 0), "reminder": dt.time(9, 0)}
REF_PREFIX = {"mission": "M", "reminder": "R"}
NOTE = "Nothing is created until the person confirms it on the screen."
TWIN_NOTE = ("The same proposal is already on the screen, waiting for the person's confirm; nothing new was saved. Ask them to tap "
             "Confirm on that card.")

# The 19 rooms of the Office (app/missions_logic.py Department), named as on the Office floor (vo-app/lib/i18n/en.ts, office.rooms), so the
# model can pick the room from what the work is about.
DEPARTMENTS: dict[str, str] = {
    "exec": "Executive Office", "sec": "Executive Secretariat (calendar, reminders, follow-through)", "bi": "Strategy & BI",
    "sales": "Sales", "care": "Customer Care", "coll": "Collections & Credit (overdue invoices, payment follow-up)", "mkt": "Marketing",
    "content": "Content Writing", "proc": "Procurement", "imp": "Imports & Shipments", "inv": "Inventory & Warehouse",
    "del": "Delivery & Logistics", "acct": "Accounting (vouchers, reconciliations, month end)", "audit": "Audit & Compliance",
    "treas": "Treasury & Expenses (cash, bank)", "hr": "HR & People", "legal": "Legal & Contracts", "it": "IT & Odoo Steward",
    "pmo": "Mission Office (task board, planning)",
}
assert set(DEPARTMENTS) == set(get_args(Department)), "DEPARTMENTS must name exactly the rooms of app/missions_logic.py"

_WHEN_HELP = "YYYY-MM-DD or YYYY-MM-DDTHH:MM, office local time"
TOOLS: dict[str, dict[str, Any]] = {
    "propose_mission": {
        "name": "propose_mission",
        "description": "Prepare a mission (a task with an owner and a due date) for the person to confirm on the screen. Use it only when the "
                       "person asks for a task, a follow-up or an action to be assigned. It creates nothing: the person confirms or "
                       "changes it on the card.",
        "input_schema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "maxLength": 200, "description": "What has to be done, short, in the person's language."},
                "department": {"type": "string", "enum": list(DEPARTMENTS),
                               "description": "The room that owns the work: " + "; ".join(f"{k} = {v}" for k, v in DEPARTMENTS.items()) + "."},
                "owner": {"type": "string", "maxLength": 100,
                          "description": "Who should do it: the name the person gave (part of it is enough). Leave it out when the person "
                                         "asking will do it; never guess a name."},
                "due": {"type": "string", "description": f"By when, {_WHEN_HELP}. A date alone means 17:00 that day. Optional."},
                "details": {"type": "string", "maxLength": 2000, "description": "The outcome wanted and what the owner needs to know. Optional."},
                "reference": {"type": "string", "maxLength": 200, "description": "An invoice number, a customer or a document it is about. Optional."},
                "proof_needed": {"type": "string", "maxLength": 500, "description": "What will prove it is done. Optional."},
            },
            "required": ["title", "department"],
            "additionalProperties": False,
        },
    },
    "propose_reminder": {
        "name": "propose_reminder",
        "description": "Prepare a private reminder for the person asking (only for them), for them to confirm on the screen. Use it only when "
                       "the person asks to be reminded. It creates nothing until they confirm.",
        "input_schema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "maxLength": 300, "description": "What to remind them of, in their language."},
                "at": {"type": "string", "description": f"When, {_WHEN_HELP}. A date alone means 09:00 that day."},
            },
            "required": ["text", "at"],
            "additionalProperties": False,
        },
    },
}


class ActionError(MetricError):
    """A bad proposal: the message goes back to the model so it can fix the call or ask the person. Never names an email."""


@dataclass
class ActionContext:
    """What the propose tools need, passed into agent.ask() by POST /chat. `saved`: the rows proposed during this question, so the router can
    link them to the conversation once the answer exists, or delete them when the question fails."""

    session: AsyncSession
    user: User
    capabilities: frozenset[Capability]
    tz: str
    session_id: uuid.UUID | None = None  # the conversation asked in (chat_sessions.id), None for a new one: where an open twin is looked for
    now: dt.datetime = field(default_factory=utcnow)
    saved: list[ChatAction] = field(default_factory=list)


def tool_definitions(capabilities: frozenset[Capability] | None) -> list[dict[str, Any]]:
    """Only the propose tools this person may use. None = none (the read-only chat)."""
    return [TOOLS[name] for name, kind in TOOL_KIND.items() if capabilities and NEEDS[kind] in capabilities]


def _text(args: dict, key: str, limit: int, *, required: bool = False) -> str | None:
    v = args.get(key)
    if v is None or (isinstance(v, str) and not v.strip()):
        if required:
            raise ActionError(f"{key} is required")
        return None
    if not isinstance(v, str):
        raise ActionError(f"{key} must be text")
    v = v.strip()
    if len(v) > limit:
        raise ActionError(f"{key} must be at most {limit} characters")
    return v


_WHEN = re.compile(r"^([0-9]{4}-[0-9]{2}-[0-9]{2})(?:[T ]([0-9]{2}):([0-9]{2}))?$")
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")  # Arabic-Indic and Persian digits


def parse_when(value: Any, *, key: str, kind: str, tz: str, now: dt.datetime) -> dt.datetime:
    """A local date or date and time -> an aware UTC datetime. Refuses a time that has already passed, and says what time it is now."""
    m = _WHEN.match(value.strip().translate(_DIGITS)) if isinstance(value, str) else None
    if m is None:
        raise ActionError(f"{key} must be {_WHEN_HELP}")
    try:
        day = dt.date.fromisoformat(m[1])
        at = dt.time(int(m[2]), int(m[3])) if m[2] else DEFAULT_TIME[kind]
    except ValueError:
        raise ActionError(f"{key} is not a real date or time") from None
    zone = ZoneInfo(tz)
    local = dt.datetime.combine(day, at, tzinfo=zone)
    when = local.astimezone(dt.UTC)
    if when <= now:
        raise ActionError(f"{key} {local:%Y-%m-%d %H:%M} has already passed: it is now {now.astimezone(zone):%Y-%m-%d %H:%M} office time "
                          f"({tz}). Ask the person for a later time.")
    return when


def local_text(when: dt.datetime | None, tz: str) -> str | None:
    """How the model is told a time: office local, with the zone, so it repeats the time the person meant (never UTC)."""
    return None if when is None else f"{when.astimezone(ZoneInfo(tz)):%Y-%m-%d %H:%M} ({tz})"


_AR_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "ـ": None})
_AR_MARKS = re.compile("[\u064B-\u0652\u0670]")  # short vowels, shadda, sukun, dagger alef


def fold(name: str) -> str:
    """A name as it is compared: one space between words, any case, and the Arabic spelling variants folded (module docstring)."""
    return _AR_MARKS.sub("", " ".join(name.split()).casefold().translate(_AR_FOLD))


async def resolve_owner(session: AsyncSession, asker: User, text: str | None) -> User:
    """The person a mission is for. See the module docstring for the rules."""
    if text is None:
        return asker  # the mission tool is offered only to people who may work missions, so the asker may own it
    needle = fold(text)
    if len(needle) < 2:
        raise ActionError("owner must be at least 2 characters of the person's name")
    workers = [r.value for r in Role if Capability.WORK_MISSIONS in ROLE_CAPABILITIES[r]]
    people = (await session.execute(
        select(User).where(User.is_active.is_(True), User.role.in_(workers)).order_by(User.full_name))).scalars().all()
    exact = [u for u in people if fold(u.full_name) == needle]
    if len(exact) == 1:
        return exact[0]
    found = [u for u in people if needle in fold(u.full_name) or needle in fold(u.email.split("@")[0])]
    if len(found) == 1:
        return found[0]
    if not found:
        raise ActionError(f'Nobody who may own a mission matches "{text}". Ask the person who should do it.')
    names = ", ".join(u.full_name for u in found[:10])
    raise ActionError(f'Several people match "{text}": {names}. Ask the person which one they mean.')


def mission_summary(*, title: str, department: str, owner: User | None, due_at: dt.datetime | None, detail: str | None, reference: str | None,
                    evidence_needed: str | None) -> dict[str, Any]:
    """What a mission card shows, in the tool's words (the screen's ActionSummary, vo-app/lib/chat.ts): the owner by full name and id, the
    due moment in UTC (the screen shows it in the person's zone). Used for the proposal and again, with the values really saved, on confirm."""
    return {"title": title, "department": department, "owner": owner.full_name if owner else None, "owner_id": str(owner.id) if owner else None,
            "due_at": as_utc(due_at).isoformat() if due_at else None, "details": detail, "reference": reference, "proof_needed": evidence_needed}


async def _mission(ctx: ActionContext, args: dict) -> tuple[dict, dict]:
    title = _text(args, "title", 200, required=True)
    department = args.get("department")
    if not isinstance(department, str) or department not in DEPARTMENTS:  # a list from the model must be refused, not crash the lookup
        raise ActionError(f"department must be one of: {', '.join(DEPARTMENTS)}")
    owner = await resolve_owner(ctx.session, ctx.user, _text(args, "owner", 100))
    due = parse_when(args["due"], key="due", kind="mission", tz=ctx.tz, now=ctx.now) if _text(args, "due", 40) else None
    detail, reference, proof = _text(args, "details", 2000), _text(args, "reference", 200), _text(args, "proof_needed", 500)
    payload = mission_summary(title=title, department=department, owner=owner, due_at=due, detail=detail, reference=reference, evidence_needed=proof)
    told = {"title": title, "department": f"{department} ({DEPARTMENTS[department]})", "owner": owner.full_name,
            "due": local_text(due, ctx.tz), "details": detail, "reference": reference, "proof_needed": proof}
    return payload, {k: v for k, v in told.items() if v is not None}


async def _reminder(ctx: ActionContext, args: dict) -> tuple[dict, dict]:
    text = _text(args, "text", 300, required=True)
    if _text(args, "at", 40) is None:
        raise ActionError("at is required")
    when = parse_when(args["at"], key="at", kind="reminder", tz=ctx.tz, now=ctx.now)
    return {"text": text, "due_at": when.isoformat()}, {"text": text, "at": local_text(when, ctx.tz), "for": "the person asking only"}


async def propose(ctx: ActionContext, name: str, args: Any) -> dict[str, Any]:
    """Check one proposal and save it as a chat_actions row in state "proposed". Returns what the model is told."""
    kind = TOOL_KIND.get(name)
    if kind is None or NEEDS[kind] not in ctx.capabilities:  # agent.ask() never routes here then; kept so this function is safe alone
        raise ActionError(f"unknown tool {name!r}")
    if not isinstance(args, dict):
        raise ActionError("parameters must be an object")
    extra = set(args) - set(TOOLS[name]["input_schema"]["properties"])
    if extra:
        raise ActionError(f"unknown parameter(s): {', '.join(sorted(extra))}")
    payload, told = await (_mission if kind == "mission" else _reminder)(ctx, args)
    twin = await open_twin(ctx, kind, payload)
    if twin is not None:
        return {"proposed": False, "already_on_screen": True, "action": twin.id, "kind": kind, "summary": told, "note": TWIN_NOTE}
    if len(ctx.saved) >= MAX_PER_QUESTION:
        raise ActionError(f"At most {MAX_PER_QUESTION} proposals per question. Tell the person what is ready to confirm.")
    row = ChatAction(user_id=ctx.user.id, kind=kind, payload=payload, state="proposed", created_at=ctx.now, expires_at=ctx.now + EXPIRES)
    ctx.session.add(row)
    await ctx.session.flush()
    ctx.saved.append(row)
    return {"proposed": True, "action": row.id, "kind": kind, "summary": told, "note": NOTE}


async def open_twin(ctx: ActionContext, kind: str, payload: dict) -> ChatAction | None:
    """A proposal of the same person, the same kind and exactly the same values that still waits for a confirm: one made earlier in this
    question, or one on an earlier answer of this conversation. None when there is none (module docstring, 2026-12-18)."""
    for a in ctx.saved:
        if a.kind == kind and a.payload == payload:
            return a
    if ctx.session_id is None:
        return None
    rows = (await ctx.session.execute(select(ChatAction).where(
        ChatAction.user_id == ctx.user.id, ChatAction.session_id == ctx.session_id, ChatAction.kind == kind,
        ChatAction.state == "proposed").order_by(ChatAction.id))).scalars()
    return next((a for a in rows if a.payload == payload and state_now(a, ctx.now) == "proposed"), None)


def state_now(a: ChatAction, now: dt.datetime) -> str:
    """The state a person sees: a proposal past its time is expired even before anybody wrote that down."""
    return "expired" if a.state == "proposed" and now >= as_utc(a.expires_at) else a.state


def card(a: ChatAction, now: dt.datetime) -> dict[str, Any]:
    """The card of one action (the API's ActionOut): its state now, what it holds, and what it made."""
    return {"id": a.id, "kind": a.kind, "state": state_now(a, now), "summary": a.payload, "result_ref": a.result_ref,
            "expires_at": as_utc(a.expires_at)}
