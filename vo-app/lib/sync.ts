import type { Lang } from "./i18n";
import { formatDateTime } from "./format";

export type Freshness = {
  state: "no_data" | "unproven" | "ok" | "stale";
  data_time: string | null;
  stale_since: string | null;
  last_run_at: string | null;
  last_run_status: string | null;
};

export type SyncRun = {
  id: number;
  kind: string;
  status: string;
  started_at: string;
  finished_at: string | null;
  created: number;
  updated: number;
  errors: number;
  failure: string | null;
  proof_ok: boolean | null;
  proof_level: string | null;
};

export type ProofCheck = { ok: boolean; n: number; mismatches: Record<string, unknown>[] };
export type Proof = {
  ok: boolean | null;
  level?: string;
  attempts?: number;
  checked_at?: string;
  error?: string;
  checks: Record<string, ProofCheck>;
};

export type Worker = { seen_at: string | null; state: string | null; alive: boolean };
export type SyncRequest = { kind: string; at: string };

export type SyncStatus = {
  freshness: Freshness;
  worker: Worker;
  request: SyncRequest | null;
  enabled: boolean;
  runs: SyncRun[];
  open_errors: number;
  errors: { id: number; model: string; source_id: number; reason: string; at: string }[];
  cursors: { model: string; write_date: string | null; updated_at: string }[];
  proof: Proof | null;
};

// The banner shows only when the copy is proven NOT to match the source. "No data yet" and "never proven" are not alarms.
export function bannerVisible(f: Freshness | null): boolean {
  return f?.state === "stale";
}

// The banner can be hidden for the rest of the browser session (Ilham asked, 2026-12-14). Hiding is tied to the last successful check it
// names, so it is one warning, not all of them: when a later check passes and the copy goes stale again, the banner names a newer check and
// shows again. A new browser session shows it again too (sessionStorage), and Sync status always shows the state.
export const BANNER_HIDDEN_KEY = "vo_stale_banner_hidden";

export function bannerKey(f: Freshness): string {
  return f.data_time ?? "never";
}

export function bannerHidden(f: Freshness, hidden: string | null): boolean {
  return hidden !== null && hidden === bannerKey(f);
}

// Order the checks are shown in; unknown names follow.
const CHECK_ORDER = ["errors", "counts", "trial_balance", "residual", "payments"];

export function orderedChecks(proof: Proof | null): [string, ProofCheck][] {
  if (!proof) return [];
  const names = Object.keys(proof.checks ?? {});
  names.sort((a, b) => (CHECK_ORDER.indexOf(a) + 100) % 100 - (CHECK_ORDER.indexOf(b) + 100) % 100 || a.localeCompare(b));
  return names.map((n) => [n, proof.checks[n]]);
}

// One short line for a mismatch row, whatever check it came from. Values are shown as they are.
export function mismatchText(row: Record<string, unknown>): string {
  return Object.entries(row)
    .map(([k, v]) => `${k}: ${typeof v === "object" && v !== null ? JSON.stringify(v) : String(v)}`)
    .join(", ");
}

export function formatTime(iso: string | null, lang: Lang = "en"): string {
  return formatDateTime(iso, lang); // the client's time zone, shown (lib/format.ts)
}

// What the screen says about the worker: never reported, alive (and what it is doing), or silent for a while.
export type WorkerView = "never" | "unconfigured" | "running" | "idle" | "disabled" | "silent";

export function workerView(w: Worker): WorkerView {
  if (!w.seen_at) return "never";
  if (!w.alive) return "silent";
  if (w.state === "unconfigured" || w.state === "running" || w.state === "disabled") return w.state;
  return "idle";
}

// "Sync now" is offered only when it can be accepted: no request waiting, nothing running, the switch on.
export function canRequest(status: SyncStatus): boolean {
  return status.enabled && !status.request && status.worker.state !== "running";
}

// The API refuses a light run before any full load has finished: the first request must be a full one.
export function hasFullLoad(runs: { kind: string; status: string }[]): boolean {
  return runs.some((r) => (r.kind === "full" || r.kind === "bootstrap") && (r.status === "ok" || r.status === "partial"));
}
