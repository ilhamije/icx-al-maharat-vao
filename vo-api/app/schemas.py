import uuid
from typing import Literal

from pydantic import BaseModel, EmailStr, Field

from app.permissions import Role


class LoginIn(BaseModel):
    email: str = Field(min_length=1, max_length=254)  # the full email or the part before the @ (app/logins.py)
    password: str = Field(min_length=1, max_length=256)


class TokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


class MeOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: Role
    language: Literal["ar", "en"]
    theme: Literal["calm", "cyber", "pixel"]
    capabilities: list[str]


class MeUpdateIn(BaseModel):
    """What a person may change about their own account look and language. Send only what changes."""

    language: Literal["ar", "en"] | None = None
    theme: Literal["calm", "cyber", "pixel"] | None = None


class PasswordChangeIn(BaseModel):
    current_password: str = Field(max_length=256)
    new_password: str = Field(max_length=256)


class UserCreateIn(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=200)
    password: str = Field(max_length=256)
    role: Role
    language: Literal["ar", "en"] = "ar"


class UserUpdateIn(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    role: Role | None = None
    language: Literal["ar", "en"] | None = None
    is_active: bool | None = None
    new_password: str | None = Field(default=None, max_length=256)


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: Role
    language: Literal["ar", "en"]
    is_active: bool


# ---- findings, alerts, review queue ----------------------------------------------------------
import datetime as _dt  # noqa: E402
from decimal import Decimal, InvalidOperation  # noqa: E402

from pydantic import field_validator  # noqa: E402

Severity = Literal["high", "medium", "low"]


class EvidenceItem(BaseModel):
    label_en: str
    label_ar: str
    value: str
    kind: Literal["text", "amount"] = "text"  # an amount is a plain number ("12500.00"); the app formats it with the currency
    currency: str | None = None  # an amount's own currency; null = the finding's


class ProposalLine(BaseModel):
    account: str = Field(min_length=1, max_length=200)
    debit: str = "0"
    credit: str = "0"

    @field_validator("debit", "credit")
    @classmethod
    def _amount(cls, v: str) -> str:
        try:
            d = Decimal(v)
        except InvalidOperation:
            raise ValueError("not a number") from None
        if not d.is_finite() or d < 0:
            raise ValueError("must be zero or more")
        return v.strip()


class ProposalOut(BaseModel):
    id: uuid.UUID
    summary: str
    lines: list[ProposalLine]
    state: Literal["draft", "approved", "rejected"]
    decided_at: _dt.datetime | None
    decision_comment: str | None


class FindingOut(BaseModel):
    id: uuid.UUID
    created_at: _dt.datetime
    source: str
    rule_code: str
    layer: int
    score: int
    severity: Severity
    reference: str
    title_en: str
    title_ar: str
    status: Literal["open", "resolved"]
    decision: Literal["valid", "error", "fraud"] | None
    decided_at: _dt.datetime | None
    ack_count: int
    acked_by_me: bool
    rule_name_en: str | None  # the friendly name of the check, from the same catalogue as the Rules screen
    rule_name_ar: str | None


class SeenByOut(BaseModel):
    name: str
    at: _dt.datetime
    me: bool


class FindingDetailOut(FindingOut):
    currency: str
    res_model: str | None
    res_id: int | None
    seen_by: list[SeenByOut]
    explanation_en: str
    explanation_ar: str
    evidence: list[EvidenceItem]
    decided_by_name: str | None
    decision_comment: str | None
    proposals: list[ProposalOut]


class SeverityCounts(BaseModel):
    high: int
    medium: int
    low: int


class FindingListOut(BaseModel):
    items: list[FindingOut]
    total: int
    has_demo: bool  # any finding in this answer is demo data (one banner on the page, not a tag on every row)
    open_counts: SeverityCounts  # unresolved findings per severity, ignoring the filters


class DecisionIn(BaseModel):
    decision: Literal["valid", "error", "fraud"]
    comment: str | None = Field(default=None, max_length=2000)


class ProposalEditIn(BaseModel):
    summary: str | None = Field(default=None, min_length=1, max_length=4000)
    lines: list[ProposalLine] | None = Field(default=None, max_length=50)


class ProposalDecisionIn(BaseModel):
    comment: str | None = Field(default=None, max_length=2000)


class RuleOut(BaseModel):
    code: str
    area: str
    name_en: str
    name_ar: str
    enabled: bool
    open_findings: int  # unresolved findings that carry this rule code


class AreaOut(BaseModel):
    key: str
    name_en: str
    name_ar: str


class ThresholdsOut(BaseModel):
    high_min: int
    medium_min: int
    default_high_min: int
    default_medium_min: int


class RulesOut(BaseModel):
    areas: list[AreaOut]
    rules: list[RuleOut]
    thresholds: ThresholdsOut
    engine_running: bool  # false until the audit engine exists: switches are stored but nothing reads them yet


class RuleSwitchIn(BaseModel):
    enabled: bool


class ThresholdsIn(BaseModel):
    high_min: int = Field(ge=2, le=100)
    medium_min: int = Field(ge=1, le=99)


class AuditEventOut(BaseModel):
    id: int
    at: _dt.datetime
    event: str
    email: str | None
    ip: str | None
    detail: dict | None


class AuditLogOut(BaseModel):
    items: list[AuditEventOut]
    total: int
    events: list[str]  # every event name present in the log, for the filter


class AuditCount(BaseModel):
    key: str  # event name, or an ISO date for by_day
    count: int


class AuditSummaryOut(BaseModel):
    days: int
    total: int
    by_event: list[AuditCount]
    by_day: list[AuditCount]


class FreshnessOut(BaseModel):
    """What every signed-in user may know (the banner): is the copy proven equal to the source, and as of when."""

    state: str  # no_data | unproven | ok | stale
    data_time: _dt.datetime | None
    stale_since: _dt.datetime | None
    last_run_at: _dt.datetime | None
    last_run_status: str | None


class SyncRunOut(BaseModel):
    id: int
    kind: str
    status: str
    started_at: _dt.datetime
    finished_at: _dt.datetime | None
    created: int
    updated: int
    errors: int
    failure: str | None
    proof_ok: bool | None  # null = no proof taken (or it could not be taken)
    proof_level: str | None


class SyncErrorOut(BaseModel):
    id: int
    model: str
    source_id: int
    reason: str
    at: _dt.datetime


class SyncCursorOut(BaseModel):
    model: str
    write_date: str | None
    updated_at: _dt.datetime


class SyncRequestIn(BaseModel):
    kind: Literal["light", "full"] = "light"  # light: what changes all day; full: everything, then the proof and the drift pass


class SyncRequestOut(BaseModel):
    kind: str
    at: _dt.datetime


class WorkerOut(BaseModel):
    """The worker's heartbeat. `seen_at` null = it never reported (not started, or the schedule is not deployed)."""

    seen_at: _dt.datetime | None
    state: str | None  # idle | running | disabled | unconfigured
    alive: bool  # reported within the last 3 minutes


class SyncStatusOut(BaseModel):
    freshness: FreshnessOut
    worker: WorkerOut
    request: SyncRequestOut | None  # a "Sync now" waiting for the worker
    enabled: bool  # the kill switch (app_settings "sync")
    runs: list[SyncRunOut]
    open_errors: int
    errors: list[SyncErrorOut]  # newest first, capped
    cursors: list[SyncCursorOut]
    proof: dict | None  # the newest proof taken (checks and the first mismatches), as stored


class ActivityNodeOut(BaseModel):
    key: str
    built: bool
    state: str  # running | ok | attention | quiet | off | not_built
    last_at: _dt.datetime | None
    count: int  # events of its own in the window


class ActivityEventOut(BaseModel):
    id: str
    at: _dt.datetime
    node: str
    type: str
    result: str  # ok | partial | failed | running | info
    detail: dict | None  # counts only; null for management
    process: str | None = None  # what was being done (sync, answer_question, review, rules); null for an event type this code does not know


class AttentionOut(BaseModel):
    key: str
    count: int | None
    path: str


class ActivityOut(BaseModel):
    generated_at: _dt.datetime
    window_hours: int
    detail: bool  # false = management: events without detail
    running: bool
    demo: bool = False  # true on a demo instance only: the Office page may then offer sample activity, labelled as such
    nodes: list[ActivityNodeOut]
    events: list[ActivityEventOut]
    attention: list[AttentionOut]


class JobOut(BaseModel):
    id: str
    process: str
    agent: str  # a node key of the roster
    tool: str | None  # what it is using now; null when nothing is
    state: str  # queued | running | done | failed
    step: str | None  # technical step name, never a record
    done: int
    total: int | None
    percent: int | None  # only for a running job that knows its total; otherwise show the step
    created_at: _dt.datetime
    started_at: _dt.datetime | None
    finished_at: _dt.datetime | None
    error: str | None


class JobsOut(BaseModel):
    queued: list[JobOut]
    running: list[JobOut]
    failed: list[JobOut]  # finished in the window
    done: list[JobOut]
    window_hours: int
