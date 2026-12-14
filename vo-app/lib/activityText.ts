import type { ActivityEvent } from "./activity";
import { fill } from "./findings";
import type { Messages } from "./i18n";

// One line of words for an event, from what its record holds. Shared by the Agent activity screen and the agent drawer of the Office, so the two
// never word the same event differently. An event this code has no words for is shown as it is, never guessed.
export function eventText(e: ActivityEvent, t: Messages): string {
  const a = t.activity;
  const types = a.types as Record<string, string>;
  if (e.type === "sync_run") {
    const d = e.detail as Record<string, number | string> | null;
    const kind = (t.sync.kinds as Record<string, string>)[String(d?.run_kind ?? "")] ?? String(d?.run_kind ?? "");
    const head = fill(types.sync_run, { kind });
    return d ? `${head}: ${fill(types.sync_run_detail, { created: d.created, updated: d.updated, deleted: d.deleted, repaired: d.repaired, errors: d.errors })}` : head;
  }
  if (e.type === "sync_proof") return `${types.sync_proof}: ${e.result === "ok" ? types.sync_proof_ok : types.sync_proof_failed}`;
  if (e.type === "question_asked") {
    // the steps are what the event record holds: how many model steps and which metrics were read (management gets no detail)
    const d = e.detail as { steps?: number; tools?: string[] } | null;
    if (!d) return types.question_asked;
    const tools = d.tools?.length ? d.tools.join(", ") : types.question_no_tools;
    return `${types.question_asked}: ${fill(types.question_detail, { steps: d.steps ?? "?", tools })}`;
  }
  const base = types[e.type] ?? e.type;
  return e.type === "finding_created" && e.detail?.demo ? `${base} (${a.demo})` : base;
}
