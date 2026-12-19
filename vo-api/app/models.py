import uuid
from datetime import UTC, date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


def as_utc(dt: datetime | None) -> datetime | None:
    """SQLite returns naive datetimes; Postgres returns aware ones. Normalise."""
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(32))
    language: Mapped[str] = mapped_column(String(2), default="ar")  # "ar" or "en"
    theme: Mapped[str] = mapped_column(String(8), default="calm")  # the look of the app: calm | cyber | pixel (saved per user)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    jti: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Set only when the token was swapped for a new one by /auth/refresh (not on logout,
    # password change or deactivation). Used for the short grace window against tab races.
    rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuditEvent(Base):
    """Auth and admin events. The plan asks for a full audit log; this is its first slice."""

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    event: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    detail: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class Finding(Base):
    """One issue found on one record (plan: vo.finding). Created by the review engine; until that
    exists the only source is the demo seed (source = "demo"), which the app labels as demo data."""

    __tablename__ = "findings"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    source: Mapped[str] = mapped_column(String(16), default="engine")  # "engine" or "demo"
    rule_code: Mapped[str] = mapped_column(String(64), index=True)
    layer: Mapped[int] = mapped_column(Integer)  # 1 rules, 2 statistics, 3 AI review
    score: Mapped[int] = mapped_column(Integer, index=True)  # 0..100, severity is derived
    reference: Mapped[str] = mapped_column(String(200))  # what the user sees, e.g. a document number
    res_model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    res_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    title_en: Mapped[str] = mapped_column(String(200))
    title_ar: Mapped[str] = mapped_column(String(200))
    explanation_en: Mapped[str] = mapped_column(Text)
    explanation_ar: Mapped[str] = mapped_column(Text)
    # list of {"label_en", "label_ar", "value"}
    evidence: Mapped[list | None] = mapped_column(JSON, nullable=True)
    currency: Mapped[str] = mapped_column(String(3), default="SAR")  # the record's currency, for amounts shown with the finding
    status: Mapped[str] = mapped_column(String(16), default="open", index=True)  # open | resolved
    decision: Mapped[str | None] = mapped_column(String(16), nullable=True)  # valid | error | fraud
    decided_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class FindingAck(Base):
    """A person saw the alert (plan: vo.alert ack_at). One row per person and finding."""

    __tablename__ = "finding_acks"
    __table_args__ = (UniqueConstraint("finding_id", "user_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    finding_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("findings.id"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ReviewDecision(Base):
    """What the reviewer decided, kept for learning (plan: vo.review.decision). Append-only."""

    __tablename__ = "review_decisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    finding_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("findings.id"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    decision: Mapped[str] = mapped_column(String(16))
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Proposal(Base):
    """A proposed entry or correction for a finding (plan: vo.proposal). Draft until a reviewer
    approves or rejects it. Nothing is written to any ERP from here (export is not built)."""

    __tablename__ = "proposals"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    finding_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("findings.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    summary: Mapped[str] = mapped_column(Text)
    # list of {"account", "debit", "credit"}; amounts are strings so no float rounding
    lines: Mapped[list | None] = mapped_column(JSON, nullable=True)
    state: Mapped[str] = mapped_column(String(16), default="draft", index=True)  # draft | approved | rejected
    edited_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_comment: Mapped[str | None] = mapped_column(Text, nullable=True)


class RuleSetting(Base):
    """Switch for one check of the catalog (app/rules_catalog.py). No row means on (the default)."""

    __tablename__ = "rule_settings"

    rule_code: Mapped[str] = mapped_column(String(64), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AppSetting(Base):
    """Small key/value settings. Today: "severity_thresholds" = {"high_min": 75, "medium_min": 40}."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SyncRun(Base):
    """One run of the sync worker (design: sync_runs). `proof` holds the counts and trial-balance comparison."""

    __tablename__ = "sync_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(16))  # bootstrap | light | full | proof
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="running", index=True)  # running|ok|partial|failed|stale
    counts: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # {model: {created, updated, skipped, errors}}
    proof: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    triggered_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)  # "Sync now" user, else the schedule


class SyncCursor(Base):
    """Where the incremental pass stopped, per model. Moved only after a page is written and committed."""

    __tablename__ = "sync_cursors"

    model: Mapped[str] = mapped_column(String(64), primary_key=True)
    write_date: Mapped[str | None] = mapped_column(String(32), nullable=True)  # as the source prints it
    last_id: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    run_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class SyncError(Base):
    """A record that could not be mapped or written. Open errors fail the proof."""

    __tablename__ = "sync_errors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(Integer, index=True)
    model: Mapped[str] = mapped_column(String(64))
    source_id: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)


class IdMapRow(Base):
    """Source id -> mirror id (design: kept here, not in Odoo). x_source_id on the mirror record is the backup."""

    __tablename__ = "id_map"

    model: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    local_id: Mapped[int] = mapped_column(Integer)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ChatSession(Base):
    """One conversation of one user in Ask the Accountant. Private: every query on it filters by user_id, there is no endpoint that
    returns another user's session, and the vendor role gets counts only (GET /chat/metadata). Deleted after VO_CHAT_RETENTION_DAYS idle."""

    __tablename__ = "chat_sessions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(120), default="")  # the first question, shortened: it is content, so it is private too
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class ChatMessage(Base):
    """One turn. `reply` holds what the screen needs to show an assistant answer again (the figures used, the data time)."""

    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("chat_sessions.id"), index=True)
    role: Mapped[str] = mapped_column(String(12))  # user | assistant
    content: Mapped[str] = mapped_column(Text)
    reply: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # {"evidence": [...], "complete": bool, "data": {...}}
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ChatAction(Base):
    """A mission or a reminder the chat prepared for its asker (plans/chat-actions-design.md). Nothing exists until the asker confirms it; then
    the mission or reminder is made by the same code as POST /missions and POST /reminders, and `result_ref` names it ("M-12", "R-5").
    Private like the conversation it came from: only the asker sees or decides it, and it is deleted with its conversation. The mission it
    made stays, with source "chat" and no link back to the conversation (decided 2026-12-16).
    `session_id` is empty only inside the question that proposed it (a first question's conversation is made after the answer exists); a
    question that fails deletes its proposals, so a stored row always has its conversation."""

    __tablename__ = "chat_actions"
    __table_args__ = (Index("ix_chat_actions_user_id_state", "user_id", "state"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("chat_sessions.id"), nullable=True, index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))  # the asker: the only person who may confirm or dismiss it
    kind: Mapped[str] = mapped_column(String(12))  # mission | reminder
    payload: Mapped[dict] = mapped_column(JSON)  # the checked proposal as the card shows it; on confirm, the values really used
    state: Mapped[str] = mapped_column(String(12), default="proposed")  # proposed | confirmed | dismissed | expired | failed
    result_ref: Mapped[str | None] = mapped_column(String(32), nullable=True)  # "M-12" or "R-5" once confirmed
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # confirmed or dismissed by the asker
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Job(Base):
    """One piece of work an agent or the worker did or is doing (office-design.md step 2). The Office floor and the queues read ONLY this.
    Rules: `step` and `error` are technical words (a model name, an error class), never a record, a name, an amount or a question;
    `done`/`total` are filled only when the job really knows its total, so a percent is never invented."""

    __tablename__ = "jobs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    process: Mapped[str] = mapped_column(String(32), index=True)  # same words as activity_logic.PROCESS_OF ("sync", ...)
    agent: Mapped[str] = mapped_column(String(32))  # a node key of activity_logic.NODES ("worker", ...)
    tool: Mapped[str | None] = mapped_column(String(32), nullable=True)  # what it is using now ("odoo_read", ...)
    state: Mapped[str] = mapped_column(String(10), default="running", index=True)  # queued | running | done | failed
    step: Mapped[str | None] = mapped_column(String(64), nullable=True)
    done: Mapped[int] = mapped_column(Integer, default=0)
    total: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ref: Mapped[str | None] = mapped_column(String(32), nullable=True)  # the record that holds the details, e.g. "sync_run:42"
    requested_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error: Mapped[str | None] = mapped_column(String(120), nullable=True)


class AlertNotice(Base):
    """One alert to one person (the outbox of the alert path). `key` = "<kind>:<episode>": the same trouble is told once per person, and a new
    episode (a new stale streak, a new silence, a new finding) is a new key. Holds no figure, name or amount: the email says what kind and how many."""

    __tablename__ = "alert_notices"
    __table_args__ = (UniqueConstraint("user_id", "key", "channel"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), index=True)
    key: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(24))  # stale | worker_silent | finding_high
    channel: Mapped[str] = mapped_column(String(8), default="email")
    state: Mapped[str] = mapped_column(String(8), default="pending", index=True)  # pending | sent | failed | skipped
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(String(60), nullable=True)  # an error class, never a message
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CostEntry(Base):
    """One question (or one job) that called a paid model, and what it cost (the SOW's cost ledger). Written after every question, answered or
    not, so a failed question that still used tokens is counted. Holds counts and money only: never the question, the answer or a figure."""

    __tablename__ = "cost_ledger"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"), nullable=True, index=True)  # none = a scheduled job
    department: Mapped[str] = mapped_column(String(16), index=True)  # a room id of the Office (vo-app/lib/officeRooms.ts), e.g. "bi"
    purpose: Mapped[str] = mapped_column(String(24))  # what paid for it, e.g. "chat"
    model: Mapped[str] = mapped_column(String(64))
    calls: Mapped[int] = mapped_column(Integer, default=0)  # model calls made for this one question
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_write_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_read_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_micros: Mapped[int] = mapped_column(Integer, default=0)  # millionths of a US dollar (app/chat/prices.py)
    ok: Mapped[bool] = mapped_column(Boolean, default=True)  # false = the question failed or was stopped
    ref: Mapped[str | None] = mapped_column(String(64), nullable=True)  # e.g. "chat_session:<id>"; never content


class Mission(Base):
    """One piece of work with an owner, a clock and evidence (SOW §07). The id is also its number on screen ("M-12"). Lives here, not in Odoo:
    a mission never writes to the books. `reference` is what the person typed (a document number, a customer), not a checked link.
    A mission a routine opened (source "routine", migration 0018, plans/routines-design.md 2026-12-18) names its routine (`schedule_id`) and
    carries `routine_key` ("coll:<routine id>:<the customer's source id>"): at most one OPEN mission per key, so the collections follow-up
    never opens two follow-ups for the same customer, whatever two runs do at the same moment."""

    __tablename__ = "missions"
    __table_args__ = (Index("ix_missions_open_routine_key", "routine_key", unique=True, postgresql_where=text("closed_at IS NULL"),
                            sqlite_where=text("closed_at IS NULL")),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(200))
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)  # the outcome wanted and what the owner needs to know
    department: Mapped[str] = mapped_column(String(16), index=True)  # a room id of the Office, as in cost_ledger
    status: Mapped[str] = mapped_column(String(16), default="inbox", index=True)  # app/missions_logic.py STATUSES
    blocked_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)  # a side state: the mission keeps its column
    owner_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"), nullable=True, index=True)
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    source: Mapped[str] = mapped_column(String(16), default="manual")  # manual | chat | finding | routine (never posted by a person)
    finding_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("findings.id"), nullable=True)
    # the routine that opened it, null for any other source; ON DELETE SET NULL keeps the mission if a routine row is ever deleted (the app
    # never deletes one, it cancels it)
    schedule_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("schedules.id", ondelete="SET NULL", name="fk_missions_schedule_id_schedules"), nullable=True)
    routine_key: Mapped[str | None] = mapped_column(String(64), nullable=True)  # see the class docstring; unique among open missions
    # the messenger message it was made from (source "message", migration 0019, 2026-12-19; SOW S12/R17); ON DELETE SET NULL: the retention
    # purge deletes old messages, and the mission stays
    message_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("messages.id", ondelete="SET NULL", name="fk_missions_message_id_messages"), nullable=True)
    reference: Mapped[str | None] = mapped_column(String(200), nullable=True)
    evidence_needed: Mapped[str | None] = mapped_column(String(500), nullable=True)  # what will prove it is done
    evidence: Mapped[str | None] = mapped_column(Text, nullable=True)  # what did prove it; filled when it moves to done
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)  # done or cancelled


class MissionEvent(Base):
    """The trail of a mission: who did what, when, and the notes people wrote. Append-only."""

    __tablename__ = "mission_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    mission_id: Mapped[int] = mapped_column(Integer, ForeignKey("missions.id"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    kind: Mapped[str] = mapped_column(String(12))  # created | moved | edited | blocked | unblocked | note
    from_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    to_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    text: Mapped[str | None] = mapped_column(Text, nullable=True)  # the note, the reason, the evidence, or the names of the edited fields


class Reminder(Base):
    """A person's own reminder, with or without a mission. Private to its owner. Shown in the app when due; nothing is sent."""

    __tablename__ = "reminders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), index=True)
    mission_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("missions.id"), nullable=True)
    text: Mapped[str] = mapped_column(String(300))
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Schedule(Base):
    """A routine (plans/routines-design.md, 2026-12-18): a piece of office work that runs by itself at a set local time on set weekdays, for
    example the morning briefing at 07:30. The id is its number on screen ("R-3"). A person sets it up as a draft; it runs only after a
    manager approves it (`approved_by`, re-checked at every run), and any change sends it back to draft. Everything it does stays inside the
    office: it never sends anything outside the app and never writes to Odoo."""

    __tablename__ = "schedules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(40))  # app/routines/registry.py KINDS
    title: Mapped[str] = mapped_column(String(120))
    params: Mapped[dict] = mapped_column(JSON, default=dict)  # the kind's own values, checked against its params
    weekdays: Mapped[list] = mapped_column(JSON)  # Python weekday numbers, Mon=0 ... Sun=6
    at_local: Mapped[str] = mapped_column(String(5))  # "HH:MM" in `tz`
    tz: Mapped[str] = mapped_column(String(64))
    recipients: Mapped[list] = mapped_column(JSON, default=list)  # user ids (strings) who get the report
    mode: Mapped[str] = mapped_column(String(8), default="act")  # shadow | act (only kinds with a mode; the briefing is always act)
    state: Mapped[str] = mapped_column(String(12), default="draft", index=True)  # draft | active | paused | cancelled
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # set on approve and on resume: a slot before it never runs, so approving at 11:00 does not fire the 07:30 slot of the same day
    active_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ScheduleRun(Base):
    """One slot of a routine: run, skipped (and why) or failed (the error class only, never a message). The unique key makes a slot run once
    even if two processes look at it; a manual run ("Run now") has its own slot, the current minute with trigger "manual", so it never takes a
    scheduled slot (2026-12-18, Build notes in plans/routines-design.md). `counts` holds numbers only."""

    __tablename__ = "schedule_runs"
    __table_args__ = (UniqueConstraint("schedule_id", "slot_at", "trigger", name="uq_schedule_runs_slot"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    schedule_id: Mapped[int] = mapped_column(Integer, ForeignKey("schedules.id", ondelete="CASCADE"), index=True)
    slot_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # the moment the run was due (UTC)
    trigger: Mapped[str] = mapped_column(String(16))  # scheduled | manual ("scheduled" is 9 letters: String(8) failed on Postgres, 2026-12-18)
    state: Mapped[str] = mapped_column(String(12), default="running", index=True)  # running | done | skipped | failed
    reason: Mapped[str | None] = mapped_column(String(40), nullable=True)  # why skipped: paused | missed | approver_not_allowed | ...
    error_class: Mapped[str | None] = mapped_column(String(80), nullable=True)
    counts: Mapped[dict] = mapped_column(JSON, default=dict)
    job_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    started_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)  # the person who pressed Run now; none for a scheduled run
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class InboxItem(Base):
    """A report a routine delivered to one person, frozen as it was at run time (Reports > Delivered). Private to that person: everybody else
    gets 404. Deleted by the routine runner after 90 days."""

    __tablename__ = "inbox_items"
    __table_args__ = (UniqueConstraint("user_id", "run_id", name="uq_inbox_items_user_id_run_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("schedule_runs.id", ondelete="CASCADE"), index=True)
    schedule_id: Mapped[int] = mapped_column(Integer)  # a copy, for the link to the routine
    kind: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(200))
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Conversation(Base):
    """A place to talk in the team messenger (SOW S12). Open to its members only: to everybody else it answers 404."""

    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(8))  # channel (listed, anyone may join) | group (by invitation) | direct (two people)
    name: Mapped[str | None] = mapped_column(String(80), nullable=True)  # none for direct
    topic: Mapped[str | None] = mapped_column(String(250), nullable=True)
    direct_key: Mapped[str | None] = mapped_column(String(80), nullable=True, unique=True)  # the two user ids, sorted: one direct chat per pair
    # Grows by one with every change in the conversation, under a row lock. A screen asks for "everything after rev N", so it also learns of
    # edits, deletions and pins, and never misses a message whose transaction ended late.
    rev: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ConversationMember(Base):
    __tablename__ = "conversation_members"

    conversation_id: Mapped[int] = mapped_column(Integer, ForeignKey("conversations.id"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), primary_key=True, index=True)
    role: Mapped[str] = mapped_column(String(8), default="member")  # owner | member
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_read_id: Mapped[int] = mapped_column(Integer, default=0)  # messages.id: anything after it, from somebody else, is unread
    muted: Mapped[bool] = mapped_column(Boolean, default=False)  # left out of the menu badge


class Message(Base):
    """One message, plain text. Deleting erases the text and keeps the row ("message deleted"). Deleted for good after VO_MESSENGER_RETENTION_DAYS."""

    __tablename__ = "messages"
    __table_args__ = (Index("ix_messages_conversation_id_id", "conversation_id", "id"), Index("ix_messages_conversation_id_rev", "conversation_id", "rev"),
                      Index("ix_messages_author_id_created_at", "author_id", "created_at"))

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int] = mapped_column(Integer, ForeignKey("conversations.id"))
    author_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    parent_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("messages.id"), nullable=True, index=True)  # a reply in the thread of that message
    body: Mapped[str] = mapped_column(Text)
    mentions: Mapped[list | None] = mapped_column(JSON(none_as_null=True), nullable=True)  # user ids, members only; none when nobody is named
    rev: Mapped[int] = mapped_column(Integer)
    pinned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    pinned_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"), nullable=True)
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class DailyOpen(Base):
    """One person opened the app on one local day (Settings.sync_tz): the SOW's adoption measure (section 20, "open My day daily").
    The app reports it while its tab is visible, at most every 30 minutes; a tab left in the background reports nothing.
    Holds no page, no question and no figure: only who, which day, and the first and last time that day."""

    __tablename__ = "daily_opens"
    __table_args__ = (UniqueConstraint("user_id", "day", name="uq_daily_opens_user_id_day"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    day: Mapped[date] = mapped_column(Date, index=True)
    first_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Decision(Base):
    """One entry of the decision log (SOW S06, "who decided what, when"; 2026-12-19). The id is its number on screen ("D-12"). Never edited:
    a decision that no longer holds is withdrawn, with who, when and why, and both stay readable, so the log stays a durable answer.
    `decided_by` is the person who took the decision (often the Owner), `recorded_by` the one who wrote it down. It may link to the mission
    it concerns and to the messenger message it came from (ON DELETE SET NULL: the mission or the message can go, the decision stays)."""

    __tablename__ = "decisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    text: Mapped[str] = mapped_column(String(500))
    decided_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    decided_on: Mapped[date] = mapped_column(Date, index=True)  # the office's day (Riyadh), never in the future
    standing: Mapped[bool] = mapped_column(Boolean, default=False)  # a standing rule ("cash expense requests need no VAT handling")
    context: Mapped[str | None] = mapped_column(String(120), nullable=True)  # where it was taken: "Weekly commercial review", typed text
    mission_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("missions.id", ondelete="SET NULL", name="fk_decisions_mission_id_missions"), nullable=True, index=True)
    message_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("messages.id", ondelete="SET NULL", name="fk_decisions_message_id_messages"), nullable=True)
    recorded_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    withdrawn_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"), nullable=True)
    withdrawn_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
