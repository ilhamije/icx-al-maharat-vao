"""What the Agent activity screen may say, as pure functions (the router only fetches the rows).

The rule from the old Al Maharat live view stands: every statement has a real record behind it.
  * a node is "ok" only when an event of its own happened in the last 24 hours; a node that is alive but has done nothing is "quiet";
  * the agents, the orchestrator and the analytics database are "not_built": they are drawn, labelled as not built, and never lit;
  * an event kind this code does not know is passed on as it is, never classified as a success.
"""

from dataclasses import dataclass

WINDOW_HOURS = 24

# Audit events that describe what the SYSTEM did. Sign-ins, password changes and user admin are not here: they are the Audit log
# screen's business, and showing who signed in on a live view would tell everyone who is online.
EVENT_NODE = {
    "sync_requested": "worker",
    "sync_stale": "proof",
    "sync_recovered": "proof",
    "finding_acknowledged": "review",
    "finding_decided": "review",
    "proposal_edited": "review",
    "proposal_approved": "review",
    "proposal_rejected": "review",
    "rule_switched": "review",
    "thresholds_changed": "review",
    "question_asked": "analyst",  # Ask the Accountant: counts only, never the question text
    "question_failed": "analyst",
    # routines (plans/routines-design.md, 2026-12-18): a run the scheduler made, and the people's acts on a routine; ids and counts only
    "routine_run": "scheduler",
    "routine_created": "scheduler",
    "routine_updated": "scheduler",
    "routine_approved": "scheduler",
    "routine_paused": "scheduler",
    "routine_resumed": "scheduler",
    "routine_cancelled": "scheduler",
    "routine_mode_changed": "scheduler",
    "routine_run_now": "scheduler",
}

# The process an event belongs to: the screen shows "process > piece > steps" so every line says what was being done and by whom.
# `node` (already on every event) is the piece. Steps are only what the event record itself holds (for a question: the metrics it called).
PROCESS_OF = {
    "sync_run": "sync", "sync_proof": "sync", "sync_requested": "sync", "sync_stale": "sync", "sync_recovered": "sync",
    "question_asked": "answer_question", "question_failed": "answer_question",
    "finding_created": "review", "finding_acknowledged": "review", "finding_decided": "review",
    "proposal_edited": "review", "proposal_approved": "review", "proposal_rejected": "review",
    "rule_switched": "rules", "thresholds_changed": "rules",
    "routine_run": "routine", "routine_created": "routine", "routine_updated": "routine", "routine_approved": "routine",
    "routine_paused": "routine", "routine_resumed": "routine", "routine_cancelled": "routine", "routine_mode_changed": "routine",
    "routine_run_now": "routine",
}


def audit_result(event: str, detail) -> str:
    """The result word of an audit event. Only question events and routine runs carry a real outcome; everything else stays neutral ("info")."""
    if event == "routine_run" and isinstance(detail, dict):
        return {"done": "ok", "failed": "failed"}.get(detail.get("state"), "info")  # a skipped run is neither
    if event == "question_failed":
        return "failed"
    if event == "question_asked":
        return "ok" if isinstance(detail, dict) and detail.get("complete") is True else "partial"
    return "info"


def process_of(event_type: str) -> str | None:
    return PROCESS_OF.get(event_type)  # an event this code does not know has no process: shown without one, never guessed

# (key, built). The specialists are listed one by one so the screen can say what is missing; the plan has 1 orchestrator + 7.
# "analyst" is built since the chat exists (2026-11-29): the chat is ONE agent that answers from fixed metrics; the plan's orchestrator and the
# other six specialists are still not built. "scheduler" is built since routines exist (2026-12-18): the loop that runs approved routines at
# their time (app/routines/runner.py); it calls no model.
NODES: tuple[tuple[str, bool], ...] = (
    ("source", True), ("worker", True), ("mirror", True), ("proof", True), ("analytics", False), ("orchestrator", False),
    ("analyst", True), ("auditor", False), ("fraud_watch", False), ("compliance", False), ("advisor", False),
    ("bookkeeper", False), ("visualiser", False), ("review", True), ("audit", True), ("scheduler", True),
)

STATES = ("running", "ok", "attention", "quiet", "off", "not_built")


@dataclass(frozen=True)
class Signals:
    """Everything the states are computed from."""

    worker_seen: bool  # the worker has reported at least once
    worker_alive: bool  # ... within the last 3 minutes
    worker_state: str | None  # idle | running | disabled | unconfigured
    last_run_status: str | None  # ok | partial | failed | running, the newest run
    last_run_recent: bool  # the newest run began within the window
    freshness: str  # no_data | unproven | ok | stale
    proof_recent: bool  # a proof was taken within the window
    open_review: int  # open findings of medium severity or higher
    counts: dict[str, int]  # events per node within the window
    chat_ready: bool = False  # Ask the Accountant is switched on and configured
    last_question_failed: bool = False  # the newest question event was a failure
    routines_ready: bool = False  # VO_ROUTINES_ENABLED and the mirror configured (the runner starts only then)
    routines_alive: bool = False  # the runner's heartbeat is under 2 minutes old
    routine_running: bool = False  # a routine run is in progress now
    last_routine_failed: bool = False  # the newest routine run failed


def node_states(sig: Signals) -> dict[str, str]:
    out = {key: "not_built" for key, built in NODES if not built}

    if not sig.worker_seen or sig.worker_state == "unconfigured":
        worker = "off"
    elif not sig.worker_alive or sig.worker_state == "disabled":
        worker = "attention"
    elif sig.worker_state == "running":
        worker = "running"
    else:
        worker = "ok" if sig.counts.get("worker", 0) else "quiet"
    out["worker"] = worker

    if sig.last_run_status is None:
        run_state = "off"
    elif sig.last_run_status == "running":
        run_state = "running"
    elif sig.last_run_status == "failed":
        run_state = "attention"
    else:
        run_state = "ok" if sig.last_run_recent else "quiet"
    out["source"] = out["mirror"] = run_state

    if sig.freshness == "stale":
        out["proof"] = "attention"
    elif sig.freshness == "ok":
        out["proof"] = "ok" if sig.proof_recent else "quiet"
    else:
        out["proof"] = "off" if sig.freshness == "no_data" else "quiet"

    if sig.open_review:
        out["review"] = "attention"
    else:
        out["review"] = "ok" if sig.counts.get("review", 0) else "quiet"
    out["audit"] = "ok" if sig.counts.get("audit", 0) else "quiet"

    if not sig.chat_ready:
        out["analyst"] = "off"
    elif sig.last_question_failed:
        out["analyst"] = "attention"
    else:
        out["analyst"] = "ok" if sig.counts.get("analyst", 0) else "quiet"

    if not sig.routines_ready:
        out["scheduler"] = "off"
    elif not sig.routines_alive or sig.last_routine_failed:
        out["scheduler"] = "attention"
    elif sig.routine_running:
        out["scheduler"] = "running"
    else:
        out["scheduler"] = "ok" if sig.counts.get("scheduler", 0) else "quiet"
    return out


def attention_list(*, freshness: str, open_errors: int, worker_seen: bool, worker_alive: bool, worker_state: str | None,
                   open_review: int, switch_on: bool) -> list[dict]:
    """What needs a person, most urgent first. `path` is the screen that handles it."""
    out: list[dict] = []
    if freshness == "stale":
        out.append({"key": "stale", "count": None, "path": "/sync"})
    if open_errors:
        out.append({"key": "sync_errors", "count": open_errors, "path": "/sync"})
    if worker_seen and not worker_alive:
        out.append({"key": "worker_silent", "count": None, "path": "/sync"})
    if not switch_on:
        out.append({"key": "switch_off", "count": None, "path": "/sync"})
    if open_review:
        out.append({"key": "review_open", "count": open_review, "path": "/review"})
    return out


def run_event(run) -> dict:
    """A sync run as an event. Counts only: no record, no name, no amount leaves the database through this screen."""
    counts = {k: v for k, v in (run.counts or {}).items() if isinstance(v, dict)}
    total = lambda key: sum(c.get(key, 0) for c in counts.values())  # noqa: E731
    return {
        "id": f"run:{run.id}", "at": run.finished_at or run.started_at, "node": "worker", "type": "sync_run",
        "result": run.status,
        "detail": {"run_kind": run.kind, "created": total("created"), "updated": total("updated"),
                   "deleted": total("deleted"), "repaired": total("repaired"), "errors": total("errors")},
    }


def proof_event(run) -> dict | None:
    proof = run.proof if isinstance(run.proof, dict) else None
    if not proof or proof.get("ok") is None:
        return None
    return {"id": f"proof:{run.id}", "at": run.finished_at or run.started_at, "node": "proof", "type": "sync_proof",
            "result": "ok" if proof["ok"] else "failed", "detail": {"level": proof.get("level")}}
