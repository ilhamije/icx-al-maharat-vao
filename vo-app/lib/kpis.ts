// Acceptance & KPIs (SOW section 20), as GET /kpis sends it (vo-api app/kpis.py). Counts, durations and dates only.
import type { Lang } from "./i18n";

export type KpiKey =
  | "latency" | "accuracy" | "permissions" | "customer_desk" | "missions" | "drafts" | "adoption" | "audit" | "voice" | "availability" | "silent_failures";
export type KpiState = "measured" | "partial" | "no_data" | "off" | "not_built";
export type Tone = "ok" | "warn" | "bad" | "info" | "muted";

export type Measure = { key: KpiKey; state: KpiState; data: Record<string, unknown> };
export type Kpis = { generated_at: string; window_days: number; sync_days: number; tz: string; measures: Measure[] };

// Green only for a measure the office really counts; "partly" in the scope's blue; built-but-empty and switched-off are quiet; not built is amber,
// because the scope expects it and it is not there yet.
export function stateTone(state: KpiState): Tone {
  if (state === "measured") return "ok";
  if (state === "partial") return "info";
  if (state === "not_built") return "warn";
  return "muted";
}

// How many measures are counted, partly counted, and not built: the three numbers in the page head.
export function tally(measures: readonly Measure[]): { measured: number; partial: number; notBuilt: number } {
  const n = (s: KpiState) => measures.filter((m) => m.state === s).length;
  return { measured: n("measured"), partial: n("partial"), notBuilt: n("not_built") };
}

// An answer time: one decimal under a minute ("3.2"), whole minutes and seconds from a minute ("1:05"). The unit is the caller's word.
export function duration(ms: number): { value: string; unit: "s" | "min" } {
  if (ms < 60_000) return { value: (Math.round(ms / 100) / 10).toFixed(1), unit: "s" };
  const total = Math.round(ms / 1000);
  return { value: `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`, unit: "min" };
}

// A local day of the sync ("2026-12-17") as "17 Dec". The API already counted the day in Riyadh time, so the label must not move it again.
export function dayLabel(date: string, lang: Lang): string {
  const d = new Date(`${date}T00:00:00Z`);
  if (Number.isNaN(d.getTime())) return date;
  return new Intl.DateTimeFormat(lang === "ar" ? "ar-SA-u-nu-latn-ca-gregory" : "en-GB", { day: "numeric", month: "short", timeZone: "UTC" }).format(d);
}

export function num(v: unknown): number {
  return typeof v === "number" && Number.isFinite(v) ? v : 0;
}

// The sum of a {role: count} map (the people who can sign in).
export function total(v: unknown): number {
  if (!v || typeof v !== "object") return 0;
  return Object.values(v as Record<string, unknown>).reduce<number>((a, b) => a + num(b), 0);
}

// One day of a strip: n of `of` (green sync runs of all runs; people who opened the app of the people who can sign in). n is null for a day
// before opens were recorded.
export type DayCount = { date: string; n: number | null; of: number };

export function dayTone(d: DayCount): Tone {
  if (d.n === null || d.of === 0) return "muted";
  return d.n >= d.of ? "ok" : "warn";
}

export function syncDays(m: Measure): DayCount[] {
  const days = (m.data.days as { date: string; runs: number; green: number }[] | undefined) ?? [];
  return days.map((d) => ({ date: d.date, n: d.green, of: d.runs }));
}

export function openDays(m: Measure): DayCount[] {
  const days = (m.data.days as { date: string; opened: number | null; of: number }[] | undefined) ?? [];
  return days.map((d) => ({ date: d.date, n: d.opened, of: d.of }));
}
