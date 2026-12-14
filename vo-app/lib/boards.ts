// Insight boards (SOW S13), as GET /boards/sales sends them (vo-api app/boards_logic.py, app/routers/boards.py). Every figure is computed by code
// from the mirror; nothing on a board is written by a model, so the "what the numbers say" lines below are filled in from the figures by code too.
import type { DataTime, Evidence } from "./chat";
import type { Period } from "./dashboards";

export type BoardCustomer = { name: string; value: number; previous: number | null; change_pct: number | null; documents: number };
export type StoppedCustomer = { name: string; previous_value: number; last_invoice: string | null; days: number | null };
export type Proof = { checked_at: string | null; level: string | null; checks: string[]; models: number | null; tb_cells: number | null };

export type SalesBoard = {
  board: "sales";
  period: Period;
  date_from: string;
  date_to: string;
  previous_from: string;
  previous_to: string;
  department: string;
  generated_at: string;
  build_ms: number;
  total: { value: number; previous: number; change_pct: number | null; documents: number };
  top_customers: BoardCustomer[];
  customers_truncated: boolean;
  top_share_pct: number | null;
  months: { month: string; value: number; in_period: boolean }[];
  stopped: { checked: number; customers: StoppedCustomer[]; dates_read: boolean };
  checks: { months_add_up: boolean };
  not_available: ("items" | "margins" | "regions")[];
  evidence: Evidence[];
  data: DataTime;
  proof: Proof;
};

// The order the proof's checks are listed in on the footer (app/sync/proof.py names them).
export const PROOF_CHECKS = ["counts", "trial_balance", "residual", "payments", "errors"] as const;

// The head's pill: reconciled only when the newest proof passed AND the board's own check holds; the data state otherwise.
export type Reconciled = "reconciled" | "not_adding_up" | "stale" | "unproven";
export function reconciledState(b: Pick<SalesBoard, "data" | "checks">): Reconciled {
  if (b.data.state === "stale") return "stale";
  if (b.data.state !== "ok") return "unproven";
  return b.checks.months_add_up ? "reconciled" : "not_adding_up";
}

// ▲ green for more sales, ▼ red for less, nothing when there is nothing to compare with (never a made-up 0%).
export function changeTone(pct: number | null): "up" | "down" | "flat" | null {
  if (pct === null) return null;
  return pct > 0 ? "up" : pct < 0 ? "down" : "flat";
}

// "12%" for a change: whole numbers under 10% get one decimal (a 3.4% move matters), larger ones none, as the SOW's board writes them.
export function changeShort(pct: number): string {
  const a = Math.abs(pct);
  return `${a < 10 ? a.toFixed(1) : Math.round(a)}%`;
}

// One line of "what the numbers say": a message key and the values to fill in. Only lines whose figures exist are returned.
export type Line =
  | { key: "salesUp" | "salesDown"; pct: number }
  | { key: "salesFlat" }
  | { key: "salesNoCompare" }
  | { key: "topShare"; n: number; pct: number }
  | { key: "rise" | "fall"; name: string; pct: number }
  | { key: "stopped"; n: number; checked: number; value: number }
  | { key: "noneStopped"; checked: number };

export function linesOf(b: SalesBoard): Line[] {
  const out: Line[] = [];
  const pct = b.total.change_pct;
  if (pct === null) out.push({ key: "salesNoCompare" });
  else if (pct > 0) out.push({ key: "salesUp", pct });
  else if (pct < 0) out.push({ key: "salesDown", pct: Math.abs(pct) });
  else out.push({ key: "salesFlat" });
  if (b.top_share_pct !== null && b.top_customers.length > 1) out.push({ key: "topShare", n: b.top_customers.length, pct: b.top_share_pct });
  const compared = b.top_customers.filter((c) => c.change_pct !== null);
  const rise = compared.reduce<BoardCustomer | null>((m, c) => (c.change_pct! > 0 && (!m || c.change_pct! > m.change_pct!) ? c : m), null);
  const fall = compared.reduce<BoardCustomer | null>((m, c) => (c.change_pct! < 0 && (!m || c.change_pct! < m.change_pct!) ? c : m), null);
  if (rise) out.push({ key: "rise", name: rise.name, pct: rise.change_pct! });
  if (fall) out.push({ key: "fall", name: fall.name, pct: Math.abs(fall.change_pct!) });
  const gone = b.stopped.customers;
  if (gone.length > 0) {
    const value = Math.round(gone.reduce((s, c) => s + c.previous_value, 0) * 100) / 100;
    out.push({ key: "stopped", n: gone.length, checked: b.stopped.checked, value });
  } else if (b.stopped.checked > 0) {
    out.push({ key: "noneStopped", checked: b.stopped.checked });
  }
  return out;
}

// "0.4 s", "2 s", "1 m 12 s": how long the board took to build, as the SOW's head line writes it.
export function buildTime(ms: number): string {
  if (ms < 1000) return `${Math.max(0.1, Math.round(ms / 100) / 10)} s`;
  const s = Math.round(ms / 1000);
  return s < 60 ? `${s} s` : `${Math.floor(s / 60)} m ${s % 60} s`;
}
