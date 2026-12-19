// Routines and the in-app inbox (plans/routines-design.md, "API and data contract", 2026-12-18): a piece of office work that runs by itself on
// set days at a set time, once a manager approved it, and the reports it leaves in each recipient's Reports > Delivered. As GET /schedules,
// /schedules/kinds, /schedules/{id}/runs and /inbox send them (vo-api app/routines/, app/routers/schedules.py, app/routers/inbox.py).
// Everything a routine does stays inside the office: nothing is sent by email or WhatsApp, nothing is written to Odoo, no AI model is called.
import type { Briefing } from "./briefing";
import { fill } from "./findings";
import type { Lang } from "./i18n";
import { formatDateTime, zoneLabel } from "./format";
import { statementPath } from "./invoices";
import { countText, type Forms } from "./plural";
import { canOpen } from "./screens";

export type ScheduleState = "draft" | "active" | "paused" | "cancelled";
export type Mode = "shadow" | "act";
export type RunTrigger = "scheduled" | "manual";
export type RunState = "running" | "done" | "skipped" | "failed";
// Why a run was skipped (the contract's list). A reason the page has no words for is shown as the API sent it. not_active and data_stale
// were added by the review fixes (2026-12-18): a routine paused, cancelled or changed during its run, and an act run while the copy of Odoo
// is not proven up to date (vo-api app/routines/runner.py, collections.py).
export const REASONS = ["paused", "missed", "approver_not_allowed", "owner_not_allowed", "no_recipients", "not_active", "data_stale"] as const;
export type Reason = (typeof REASONS)[number];

export type PersonRef = { id: string; name: string };
// ok: the person may still receive it (active, and holds the kind's audience capability). One who may not is left out at every run.
export type Recipient = PersonRef & { ok: boolean };
// error_class is a class name only ("MirrorUnavailable"), never a message; counts are whole numbers by name ({delivered: 2}).
export type Run = {
  id: string;
  slot_at: string;
  trigger: RunTrigger;
  state: RunState;
  reason: string | null;
  error_class: string | null;
  counts: Record<string, number>;
  started_at: string;
  finished_at: string | null;
};
// at_local is "HH:MM" in the routine's own zone (tz, the office's: Asia/Riyadh); next_run_at is UTC and null unless the routine is active.
export type Schedule = {
  id: number;
  kind: string;
  title: string;
  params: Record<string, unknown>;
  weekdays: number[];
  at_local: string;
  tz: string;
  recipients: Recipient[];
  mode: Mode;
  state: ScheduleState;
  created_by: PersonRef;
  approved_by: PersonRef | null;
  approved_at: string | null;
  next_run_at: string | null;
  last_run: Run | null;
  created_at: string;
  updated_at: string;
};
export type ScheduleList = { items: Schedule[]; limit: number };
// One setting of a kind, with where its default comes from (shown in the form next to the value). type "user": a person's id (the collections
// follow-up's owner). The briefing has none.
export type KindParam = {
  key: string;
  type: "number" | "user" | string;
  default: number | string | null;
  min: number | null;
  max: number | null;
  unit: string | null;
  source: string;
  required: boolean;
};
export type KindInfo = {
  kind: string;
  audience: string;
  default_title: string; // English, from the API: the screens name a kind in the page's language instead (reports.kinds)
  default_at: string;
  default_weekdays: number[];
  has_mode: boolean;
  params: KindParam[];
};

// ---- the inbox (Reports > Delivered) ----

// title: written by the API in English ("Morning briefing EB-2026-12-19"), like the routine missions' titles (the Arabic title is an open item).
export type InboxItem = { id: string; run_id: string; schedule_id: number | null; kind: string; title: string; created_at: string; read_at: string | null };
export type Inbox = { items: InboxItem[]; unread: number };
// The briefing exactly as GET /briefing gave it to that recipient when the routine ran (its findings block is empty for a person who may not
// see findings), so it opens and prints the same as the live page.
export type BriefingReport = { kind: "briefing"; briefing: Briefing };
// The collections follow-up (S5). Its table is drawn by components/CollectionsReport.tsx, the REPORT_VIEWS entry for this kind in
// components/DeliveredReport.tsx. Amounts are SAR, the company currency (money is always SAR, decided 2026-12-14).
export type CollectionsDecision = "made" | "would_make" | "already_followed" | "unmatched_check" | "over_cap";
export type CollectionsRow = {
  partner_id: number;
  partner: string;
  overdue_sar: number;
  invoices: number;
  oldest_number: string | null;
  oldest_due: string | null;
  balance_sar: number;
  decision: CollectionsDecision;
  mission_id: number | null;
};
export type CollectionsReport = {
  kind: "collections_followup";
  mode: Mode;
  params: Record<string, unknown>;
  as_of: string;
  data_time: string | null;
  summary: Record<"customers_overdue" | "made" | "would_make" | "already_followed" | "unmatched_check" | "below_min" | "over_cap", number>;
  rows: CollectionsRow[];
};
export type ReportPayload = BriefingReport | CollectionsReport | { kind: string };
export type InboxDetail = InboxItem & { payload: ReportPayload };

export function isBriefingReport(p: ReportPayload | null | undefined): p is BriefingReport {
  return !!p && p.kind === "briefing" && typeof (p as BriefingReport).briefing === "object" && (p as BriefingReport).briefing !== null;
}

// ---- the collections follow-up's report (S5) ----

// Its table is drawn only when the payload carries its rows and its summary; anything else shows "cannot be shown yet", never a broken table.
export function isCollectionsReport(p: ReportPayload | null | undefined): p is CollectionsReport {
  if (!p || p.kind !== "collections_followup") return false;
  const c = p as CollectionsReport;
  return Array.isArray(c.rows) && typeof c.summary === "object" && c.summary !== null;
}

// The decisions in the order the summary reads them. "made" only in act mode, "would_make" only in shadow mode (contract, "Payloads").
export const DECISIONS: readonly CollectionsDecision[] = ["made", "would_make", "already_followed", "unmatched_check", "over_cap"];

// The summary line's counts, in the order it is read: the overdue customers, what the run made (act) or would make (shadow), then each reason
// a customer got no new mission. The main figure is always shown, even at 0; a reason with 0 customers is left out. Customers under the
// minimum are counted, not listed (contract), so they appear here only.
export function collectionsCounts(r: Pick<CollectionsReport, "mode" | "summary">): Record<string, number> {
  const s = (r.summary ?? {}) as Record<string, unknown>;
  const n = (k: string): number => (typeof s[k] === "number" && Number.isFinite(s[k]) ? (s[k] as number) : 0);
  const main = r.mode === "act" ? "made" : "would_make";
  const out: Record<string, number> = { customers_overdue: n("customers_overdue"), [main]: n(main) };
  for (const k of ["already_followed", "unmatched_check", "over_cap", "below_min"]) if (n(k) > 0) out[k] = n(k);
  return out;
}

// The colour of a decision: green a mission made, blue one it would make, amber a payment to check first, grey nothing to do today.
export function decisionTone(d: string): Tone {
  return d === "made" ? "ok" : d === "would_make" ? "info" : d === "unmatched_check" ? "warn" : "muted";
}

export const missionPath = (id: number): string => `/missions?m=${id}`;

// Where a row of the report leads: its mission on the board (when one was made or is already open) and the customer's statement, each only
// for a person whose role opens that page. partner_id is the mirror id of the top-level partner (contract), what the statement page takes.
export function rowLinks(row: Pick<CollectionsRow, "partner_id" | "mission_id">, caps: readonly string[]): { mission: string | null; statement: string | null } {
  const id = (v: unknown): v is number => typeof v === "number" && Number.isInteger(v) && v > 0;
  return {
    mission: id(row.mission_id) && canOpen(caps, "/missions") ? missionPath(row.mission_id) : null,
    statement: id(row.partner_id) && canOpen(caps, "/invoices") ? statementPath(row.partner_id, "customer") : null,
  };
}

// Fired on the window when a delivered report was opened (and so marked read): "Needs you" on the Dashboard reads its list again at once.
export const INBOX_EVENT = "vo:inbox-changed";
// The page's limits: the list of the Dashboard's "Needs you" and the Delivered tab (the API's most is 50).
export const INBOX_LIMIT = 50;

export const routineNo = (id: number): string => `R-${id}`;

// Newest first; an item with a broken date goes last rather than first.
export function newestFirst(items: readonly InboxItem[]): InboxItem[] {
  const at = (x: InboxItem) => {
    const n = Date.parse(x.created_at);
    return Number.isNaN(n) ? -Infinity : n;
  };
  return [...items].sort((a, b) => at(b) - at(a));
}

// An inbox item id from the address: the API's ids are UUIDs, anything else is "not found" without a request.
export function inboxId(raw: string | null | undefined): string | null {
  return raw && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(raw) ? raw.toLowerCase() : null;
}

// ---- days and times ----

// Python's weekday numbers, as the API sends them: Monday 0 ... Sunday 6. Shown from Saturday, the first day of the client's week; the
// default Saturday to Thursday comes from the kind (GET /schedules/kinds), never from here.
export const WEEK: readonly number[] = [5, 6, 0, 1, 2, 3, 4];

// The chosen days once each, in the order of the week as shown. Numbers outside 0-6 are dropped.
export function inWeekOrder(days: readonly number[]): number[] {
  return WEEK.filter((d) => days.includes(d));
}

// Days next to each other in the week as shown (Saturday first) form one run. The week does not wrap: Friday and Saturday are its two ends.
export function dayRuns(days: readonly number[]): number[][] {
  const runs: number[][] = [];
  let pos = -2;
  for (const d of inWeekOrder(days)) {
    const p = WEEK.indexOf(d);
    if (p === pos + 1 && runs.length) runs[runs.length - 1].push(d);
    else runs.push([d]);
    pos = p;
  }
  return runs;
}

// "Sat–Thu", "Sat, Sun, Tue", "Every day". `names` is indexed by the API's number (Monday 0). A run of three days or more is written as a range.
export function weekdaysText(days: readonly number[], names: readonly string[], everyDay: string, none: string): string {
  const runs = dayRuns(days);
  if (runs.length === 0) return none;
  if (runs.length === 1 && runs[0].length === 7) return everyDay;
  return runs.map((r) => (r.length >= 3 ? `${names[r[0]]}–${names[r[r.length - 1]]}` : r.map((d) => names[d]).join(", "))).join(", ");
}

export function isTime(v: string): boolean {
  return /^([01]\d|2[0-3]):[0-5]\d$/.test(v);
}

// "07:30 Saudi Arabia": the time in the routine's own zone, labelled by country as every time in the app is (decided 2026-12-03).
export function atText(s: Pick<Schedule, "at_local" | "tz">, lang: Lang, now: Date = new Date()): string {
  return `${s.at_local} ${zoneLabel(now, s.tz, lang)}`;
}

// When it runs next, in the reader's own zone with the Saudi time beside it when they differ (formatDateTime). Empty unless active.
export function nextRunText(s: Pick<Schedule, "state" | "next_run_at">, lang: Lang, userZone?: string): string {
  if (s.state !== "active" || !s.next_run_at) return "";
  return formatDateTime(s.next_run_at, lang, userZone);
}

// ---- who may press what ----

// The buttons of a routine, in the order they are shown. Edit is apart (it opens the form). The capabilities are the API's (contract,
// "Capabilities"): manage_routines drafts, edits, pauses and cancels; approve_routines approves, resumes and runs now. A button the person may
// not press is not shown; the API checks again.
export type Action = "approve" | "run" | "pause" | "resume" | "cancel" | "mode";
export function actionsFor(s: Pick<Schedule, "state">, caps: readonly string[]): Action[] {
  const manage = caps.includes("manage_routines");
  const approve = caps.includes("approve_routines");
  const out: Action[] = [];
  if (s.state === "draft" && approve) out.push("approve");
  if (s.state === "active" && approve) out.push("run");
  if (s.state === "active" && manage) out.push("pause");
  if (s.state === "paused" && approve) out.push("resume");
  if (s.state !== "cancelled" && manage) out.push("cancel");
  return out;
}

// Editing a routine that runs sends it back to draft (the API clears its approval), so a manager approves the new version.
export function canEdit(s: Pick<Schedule, "state">, caps: readonly string[]): boolean {
  return s.state !== "cancelled" && caps.includes("manage_routines");
}
export const editResetsApproval = (s: Pick<Schedule, "state">): boolean => s.state === "active" || s.state === "paused";

// The shadow / act switch (POST /schedules/{id}/mode): management only, only for a kind that has a mode (the collections follow-up), never on a
// cancelled routine. It is one of the routine's buttons (buttonsFor), with its own question first.
export function canSetMode(s: Pick<Schedule, "state" | "kind">, caps: readonly string[], kinds: readonly KindInfo[]): boolean {
  return s.state !== "cancelled" && caps.includes("approve_routines") && !!kinds.find((k) => k.kind === s.kind)?.has_mode;
}

// The mode the switch moves a routine to: shadow (it only reports what it would make) <-> act (it opens the missions).
export const modeTarget = (s: Pick<Schedule, "mode">): Mode => (s.mode === "shadow" ? "act" : "shadow");

// Every button of a routine as shown: actionsFor's, with the shadow/act switch before Cancel (which stays last) when the person may use it.
export function buttonsFor(s: Pick<Schedule, "state" | "kind">, caps: readonly string[], kinds: readonly KindInfo[]): Action[] {
  const out = actionsFor(s, caps);
  if (!canSetMode(s, caps, kinds)) return out;
  const at = out.indexOf("cancel");
  return at < 0 ? [...out, "mode"] : [...out.slice(0, at), "mode", ...out.slice(at)];
}

// Whether the question before approve, resume or Run now also says that the routine opens missions itself: a kind with a mode, in act mode
// (the spec-drift review, 2026-12-18). Editing a routine sends it back to draft but keeps its mode, so approving it again makes missions at
// once; only the mode switch's own question said so before.
export function warnsOfMissions(s: Pick<Schedule, "kind" | "mode">, a: Action, kinds: readonly KindInfo[]): boolean {
  return (a === "approve" || a === "resume" || a === "run") && s.mode === "act" && !!kinds.find((k) => k.kind === s.kind)?.has_mode;
}

// The body of a button's POST: only the switch sends one ({mode} it moves to); the others send none.
export function actionBody(s: Pick<Schedule, "mode">, a: Action): string | undefined {
  return a === "mode" ? JSON.stringify({ mode: modeTarget(s) }) : undefined;
}

// The person a kind's "user" setting names (the collections follow-up's owner, params.owner_id), with the name from the people who may own
// missions (GET /missions); ok false when they are no longer among them (the API then refuses the approval and skips every run,
// owner_not_allowed). Null when the kind has no such setting, it is empty, or the people are not read yet.
export function ownerOf(s: Pick<Schedule, "kind" | "params">, kinds: readonly KindInfo[], people: readonly PersonRef[] | null): Recipient | null {
  const key = kinds.find((k) => k.kind === s.kind)?.params.find((p) => p.type === "user")?.key;
  const id = key ? s.params?.[key] : null;
  if (typeof id !== "string" || !id || people === null) return null;
  const found = people.find((p) => p.id === id);
  return { id, name: found?.name ?? "", ok: !!found };
}

export function actionPath(id: number, a: Action): string {
  return `/schedules/${id}/${a}`;
}

// A refusal of the API. The routine routes answer {"detail": {"code": "recipients_not_allowed", "names": [...]}} (vo-api app/routines/service.py),
// and the screen words the code in its own language (reports.codes); `values` fill its blanks ({names}, {limit}, {minutes}). A plain
// {"detail": "Routine not found"} or a list of field errors (FastAPI's 422) has no code: its own words are kept in `text` (English).
export type Refusal = { code: string | null; values: Record<string, string | number>; text: string | null };
export function refusalOf(body: unknown): Refusal {
  const d = (body as { detail?: unknown } | null)?.detail;
  if (typeof d === "string") return { code: null, values: {}, text: d.trim() || null };
  if (Array.isArray(d)) {
    const msgs = d.map((x) => (x as { msg?: unknown })?.msg).filter((m): m is string => typeof m === "string" && m.trim() !== "");
    return { code: null, values: {}, text: msgs.length ? msgs.join("; ") : null };
  }
  if (d && typeof d === "object") {
    const o = d as Record<string, unknown>;
    const values: Record<string, string | number> = {};
    for (const [k, v] of Object.entries(o)) {
      if (typeof v === "string" || typeof v === "number") values[k] = v;
      else if (Array.isArray(v)) values[k] = v.filter((x) => typeof x === "string" || typeof x === "number").join(", ");
    }
    const message = typeof o.message === "string" && o.message.trim() ? o.message.trim() : null;
    return { code: typeof o.code === "string" ? o.code : null, values, text: message };
  }
  return { code: null, values: {}, text: null };
}

// The refusal in the page's words when it knows the code, else the API's own words, else null (the caller then says it by the status).
export function refusalText(r: Refusal, codes: Record<string, string>): string | null {
  if (r.code && codes[r.code]) return fill(codes[r.code], r.values);
  return r.text;
}

// Why the API refused a button, by its status and code: 503 routines_off (VO_ROUTINES_ENABLED is false, or the copy of Odoo is not set up);
// 409 paused (the office is paused in the control tower); any other 409 (code "state"): the routine changed meanwhile; 429 too_soon (Run now
// was used less than 10 minutes ago).
export type ActionFailure = "off" | "paused" | "conflict" | "tooSoon" | "forbidden" | "notFound" | "bad" | "failed";
export function actionFailure(status: number, code: string | null): ActionFailure {
  if (status === 503) return "off";
  if (status === 409) return code === "paused" ? "paused" : "conflict";
  if (status === 429) return "tooSoon";
  if (status === 403) return "forbidden";
  if (status === 404) return "notFound";
  if (status === 400 || status === 422) return "bad";
  return "failed";
}

// ---- the list ----

// The API's order (the routines in use by number, then the newest cancelled ones), with a routine cancelled since kept at the end.
export function routineOrder(items: readonly Schedule[]): Schedule[] {
  return [...items].sort((a, b) => Number(a.state === "cancelled") - Number(b.state === "cancelled"));
}
// At most `limit` routines that are not cancelled (the API answers 409 for the next one); the New button is off at the limit.
export const liveCount = (items: readonly Schedule[]): number => items.filter((s) => s.state !== "cancelled").length;

export type Tone = "ok" | "warn" | "bad" | "info" | "muted";
export function stateTone(s: ScheduleState): Tone {
  return s === "active" ? "ok" : s === "draft" ? "warn" : s === "paused" ? "info" : "muted";
}
export function runTone(s: RunState): Tone {
  return s === "done" ? "ok" : s === "failed" ? "bad" : s === "running" ? "info" : "muted";
}

// A run's counts in words ("delivered to 2 people, 1 without the findings"). A count the page has no words for is written as its name and
// number, never dropped.
export function countsText(counts: Record<string, number> | null | undefined, words: Record<string, string | Forms>, lang: Lang): string {
  if (!counts) return "";
  return Object.entries(counts)
    .filter(([, n]) => typeof n === "number" && Number.isFinite(n))
    .map(([k, n]) => (words[k] ? countText(words[k], n, lang) : `${k.replace(/_/g, " ")} ${n}`))
    .join(", ");
}

// A skipped run's reason in words, or as the API sent it.
export function reasonText(reason: string | null, words: Record<string, string>): string {
  if (!reason) return "";
  return words[reason] ?? reason;
}

// ---- the form ----

export const TITLE_MAX = 120; // schedules.title is String(120)

// What the form sends (POST /schedules, PATCH /schedules/{id}). An empty title is left out, so the API names it after its kind.
export type ScheduleValues = { kind: string; title: string; params: Record<string, unknown>; weekdays: number[]; at_local: string; recipients: string[] };
export function scheduleBody(v: ScheduleValues): Record<string, unknown> {
  const body: Record<string, unknown> = { kind: v.kind, params: v.params, weekdays: inWeekOrder(v.weekdays), at_local: v.at_local, recipients: [...new Set(v.recipients)] };
  const title = v.title.trim();
  if (title) body.title = title.slice(0, TITLE_MAX);
  return body;
}

// A new routine of a kind starts with the kind's own defaults (GET /schedules/kinds, each with its source); a setting without a default (the
// collections follow-up's owner) starts empty and the person fills it in.
export function paramDefaults(info: Pick<KindInfo, "params"> | null | undefined): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const p of info?.params ?? []) if (p.default !== null && p.default !== undefined) out[p.key] = p.default;
  return out;
}

// What still keeps the form from being sent, first problem first, in the order of the form; null when it can go (the API checks again and
// names who does not qualify). `info` is the kind as GET /schedules/kinds describes it: its settings are checked against their bounds.
export type FormProblem = "kind" | "weekdays" | "time" | "params" | "recipients";
export function formProblem(v: ScheduleValues, info?: Pick<KindInfo, "params"> | null): FormProblem | null {
  if (!v.kind) return "kind";
  if (inWeekOrder(v.weekdays).length === 0) return "weekdays";
  if (!isTime(v.at_local)) return "time";
  if (paramProblem(info, v.params)) return "params";
  if (v.recipients.length === 0) return "recipients";
  return null;
}

// The first setting of a kind that cannot be sent, and why: empty (a setting the kind needs, or one that has a default: sent empty, the API
// would keep nothing in its place), not a number, or below its least or above its most (the kind's own bounds). A person (type "user") is
// only checked for being chosen: whether they may own missions is the API's check (it names the reason).
export type ParamWhy = "missing" | "number" | "low" | "high";
export type ParamProblem = { key: string; why: ParamWhy; param: KindParam };
export function paramProblem(info: Pick<KindInfo, "params"> | null | undefined, params: Record<string, unknown>): ParamProblem | null {
  for (const p of info?.params ?? []) {
    const v = params[p.key];
    if (v === null || v === undefined || v === "") {
      if (p.required || (p.default !== null && p.default !== undefined)) return { key: p.key, why: "missing", param: p };
      continue;
    }
    if (p.type === "user") {
      if (typeof v !== "string") return { key: p.key, why: "missing", param: p };
      continue;
    }
    if (typeof v !== "number" || !Number.isFinite(v)) return { key: p.key, why: "number", param: p };
    if (p.min !== null && p.min !== undefined && v < p.min) return { key: p.key, why: "low", param: p };
    if (p.max !== null && p.max !== undefined && v > p.max) return { key: p.key, why: "high", param: p };
  }
  return null;
}

// A number field's text as the setting's value: empty is no value (null), anything else its number (NaN when it is not one, which
// paramProblem refuses, so it is never sent).
export function numberFromInput(raw: string): number | null {
  const v = raw.trim();
  return v === "" ? null : Number(v);
}

// Who can own the missions: the people who may own missions (GET /missions), then the person already chosen if they are no longer among them
// (ok false, so the form marks them instead of silently showing nobody).
export function ownerChoices(people: readonly PersonRef[], current: string | null | undefined): Recipient[] {
  const out: Recipient[] = people.map((p) => ({ ...p, ok: true }));
  if (current && !out.some((p) => p.id === current)) out.push({ id: current, name: "", ok: false });
  return out;
}

// Who can be picked: the people the office lists (`people`), then anyone already on the routine who is not among them, so editing never
// silently drops a recipient. `ok` false marks a person who may no longer receive it (the API leaves them out at every run).
export function recipientChoices(people: readonly PersonRef[], current: readonly Recipient[]): Recipient[] {
  const out: Recipient[] = people.map((p) => ({ ...p, ok: current.find((c) => c.id === p.id)?.ok ?? true }));
  for (const c of current) if (!out.some((p) => p.id === c.id)) out.push(c);
  return out;
}

// "to Mr. Naeem, Mr. Muhammad", naming at most `max` people and counting the rest.
export function recipientsText(rs: readonly PersonRef[], lang: Lang, words: { more: string | Forms; none: string }, max = 3): string {
  if (rs.length === 0) return words.none;
  const names = rs.slice(0, max).map((r) => r.name).join(lang === "ar" ? "، " : ", ");
  return rs.length > max ? `${names} ${countText(words.more, rs.length - max, lang)}` : names;
}

// The one line under a routine's title: "Sat–Thu · 07:30 Saudi Arabia · to Mr. Naeem, Mr. Muhammad".
export function scheduleLine(s: Schedule, lang: Lang, w: { days: readonly string[]; everyDay: string; noDays: string; to: string; more: string | Forms; nobody: string }): string {
  const days = weekdaysText(s.weekdays, w.days, w.everyDay, w.noDays);
  return `${days} · ${atText(s, lang)} · ${fill(w.to, { names: recipientsText(s.recipients, lang, { more: w.more, none: w.nobody }) })}`;
}
