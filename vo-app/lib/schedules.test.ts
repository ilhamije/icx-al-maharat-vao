import { describe, expect, it } from "vitest";
import { formatDateTime } from "./format";
import { dictionaries } from "./i18n";
import { en } from "./i18n/en";
import {
  actionBody, actionFailure, actionPath, actionsFor, atText, buttonsFor, canEdit, canSetMode, collectionsCounts, countsText, dayRuns, DECISIONS,
  decisionTone, editResetsApproval, formProblem, inboxId, inWeekOrder, isBriefingReport, isCollectionsReport, isTime, liveCount, missionPath,
  modeTarget, newestFirst, nextRunText, numberFromInput, ownerChoices, ownerOf, paramDefaults, paramProblem, reasonText, recipientChoices,
  recipientsText, REASONS, routineNo, refusalOf, refusalText, routineOrder, rowLinks, runTone, scheduleBody, scheduleLine, stateTone,
  warnsOfMissions, weekdaysText, WEEK, type CollectionsReport, type InboxItem, type KindInfo, type KindParam, type Schedule, type ScheduleValues,
} from "./schedules";

const DAYS = en.reports.days.short;
const MANAGEMENT = ["view_dashboards", "manage_routines", "approve_routines"];
const ICX_ADMIN = ["view_dashboards", "manage_routines"];

const S: Schedule = {
  id: 3, kind: "briefing", title: "Morning briefing", params: {}, weekdays: [5, 6, 0, 1, 2, 3], at_local: "07:30", tz: "Asia/Riyadh",
  recipients: [{ id: "u1", name: "Mr. Naeem", ok: true }, { id: "u2", name: "Mr. Muhammad", ok: true }], mode: "act", state: "active",
  created_by: { id: "u9", name: "Ilham" }, approved_by: { id: "u1", name: "Mr. Naeem" }, approved_at: "2026-12-18T08:00:00Z",
  next_run_at: "2026-12-19T04:30:00Z", last_run: null, created_at: "2026-12-18T07:00:00Z", updated_at: "2026-12-18T08:00:00Z",
};
// The collections follow-up's settings as the contract lists them (plans/routines-design.md, "Routes", GET /schedules/kinds): each default with its
// source. The bounds here are this test's own; the page reads the real ones from the API.
const COLL_PARAMS: KindParam[] = [
  { key: "overdue_days", type: "number", default: 30, min: 1, max: 365, unit: "days", source: "ops/OPS_commands.md line 12, CMD-04", required: false },
  { key: "min_amount_sar", type: "number", default: 200, min: 0, max: null, unit: "SAR", source: "Dr. Mohamed, 2026-10-14", required: false },
  { key: "unmatched_hold_sar", type: "number", default: 200, min: 0, max: null, unit: "SAR", source: "Ilham, 2026-10-17", required: false },
  { key: "max_missions", type: "number", default: 10, min: 1, max: 50, unit: "missions", source: "office default", required: false },
  { key: "due_in_days", type: "number", default: 2, min: 1, max: 30, unit: "days", source: "office default", required: false },
  { key: "owner_id", type: "user", default: null, min: null, max: null, unit: null, source: "chosen by the manager", required: true },
];
// as GET /schedules/kinds sends them (vo-api app/routines/registry.py Kind.out)
const KINDS: KindInfo[] = [
  { kind: "briefing", audience: "view_dashboards", default_title: "Morning briefing", default_at: "07:30", default_weekdays: [5, 6, 0, 1, 2, 3], has_mode: false, params: [] },
  { kind: "collections_followup", audience: "view_dashboards", default_title: "Collections follow-up", default_at: "09:30", default_weekdays: [5, 6, 0, 1, 2, 3], has_mode: true, params: COLL_PARAMS },
];
const COLL: Schedule = { ...S, id: 7, kind: "collections_followup", title: "Collections follow-up", mode: "shadow", params: { overdue_days: 30, owner_id: "u5" } };

describe("the week as the client counts it", () => {
  it("starts on Saturday and uses the API's numbers (Monday 0 ... Sunday 6)", () => {
    expect(WEEK).toEqual([5, 6, 0, 1, 2, 3, 4]);
    expect(DAYS[5]).toBe("Sat");
    expect(DAYS[4]).toBe("Fri");
    expect(inWeekOrder([0, 5, 4, 9, -1, 5])).toEqual([5, 0, 4]);
  });
  it("writes Saturday to Thursday as one range, and days apart one by one", () => {
    expect(weekdaysText([5, 6, 0, 1, 2, 3], DAYS, "Every day", "No day")).toBe("Sat–Thu");
    expect(weekdaysText([0, 1, 2, 3, 4, 5, 6], DAYS, "Every day", "No day")).toBe("Every day");
    expect(weekdaysText([5, 6, 1], DAYS, "Every day", "No day")).toBe("Sat, Sun, Tue");
    expect(weekdaysText([5, 6, 0, 2, 3, 4], DAYS, "Every day", "No day")).toBe("Sat–Mon, Wed–Fri");
    expect(weekdaysText([], DAYS, "Every day", "No day")).toBe("No day");
  });
  it("does not join Friday and Saturday: they are the two ends of the week", () => {
    expect(dayRuns([4, 5])).toEqual([[5], [4]]);
    expect(weekdaysText([4, 5, 6], DAYS, "Every day", "No day")).toBe("Sat, Sun, Fri");
  });
  it("accepts a time only as HH:MM on a 24-hour clock", () => {
    for (const ok of ["07:30", "00:00", "23:59"]) expect(isTime(ok)).toBe(true);
    for (const bad of ["7:30", "24:00", "07:60", "07:30:00", ""]) expect(isTime(bad)).toBe(false);
  });
  it("labels the routine's time with its zone's country, and the next run in the reader's zone with the Saudi time beside it", () => {
    expect(atText(S, "en")).toBe("07:30 Saudi Arabia");
    expect(nextRunText(S, "en", "Asia/Riyadh")).toBe(formatDateTime(S.next_run_at, "en", "Asia/Riyadh"));
    expect(nextRunText(S, "en", "Asia/Riyadh")).toContain("07:30");
    expect(nextRunText(S, "en", "Asia/Jakarta")).toBe("19/12/2026, 11:30 Indonesia · 07:30 Saudi Arabia");
    expect(nextRunText({ ...S, state: "paused" }, "en")).toBe("");
    expect(nextRunText({ ...S, next_run_at: null }, "en")).toBe("");
  });
  it("says in one line when it runs and who gets it", () => {
    const w = { days: DAYS, everyDay: "Every day", noDays: "No day", to: "to {names}", more: en.reports.routines.more, nobody: "nobody" };
    expect(scheduleLine(S, "en", w)).toBe("Sat–Thu · 07:30 Saudi Arabia · to Mr. Naeem, Mr. Muhammad");
    const many = [1, 2, 3, 4, 5].map((i) => ({ id: `p${i}`, name: `P${i}` }));
    expect(recipientsText(many, "en", { more: en.reports.routines.more, none: "nobody" })).toBe("P1, P2, P3 and 2 more");
    expect(recipientsText([], "en", { more: en.reports.routines.more, none: "nobody" })).toBe("nobody");
  });
});

describe("who may press what", () => {
  it("lets management approve a draft and run an active routine; the ICX admin only drafts, edits, pauses and cancels", () => {
    expect(actionsFor({ state: "draft" }, MANAGEMENT)).toEqual(["approve", "cancel"]);
    expect(actionsFor({ state: "draft" }, ICX_ADMIN)).toEqual(["cancel"]);
    expect(actionsFor({ state: "active" }, MANAGEMENT)).toEqual(["run", "pause", "cancel"]);
    expect(actionsFor({ state: "active" }, ICX_ADMIN)).toEqual(["pause", "cancel"]);
    expect(actionsFor({ state: "paused" }, MANAGEMENT)).toEqual(["resume", "cancel"]);
    expect(actionsFor({ state: "paused" }, ICX_ADMIN)).toEqual(["cancel"]);
  });
  it("offers nothing on a cancelled routine, and nothing to a person without the routine capabilities", () => {
    expect(actionsFor({ state: "cancelled" }, MANAGEMENT)).toEqual([]);
    expect(canEdit({ state: "cancelled" }, MANAGEMENT)).toBe(false);
    for (const state of ["draft", "active", "paused"] as const) {
      expect(actionsFor({ state }, ["view_dashboards"])).toEqual([]);
      expect(canEdit({ state }, ["view_dashboards"])).toBe(false);
      expect(canEdit({ state }, ICX_ADMIN)).toBe(true);
    }
  });
  it("warns that saving a routine that runs sends it back for approval", () => {
    expect(editResetsApproval({ state: "active" })).toBe(true);
    expect(editResetsApproval({ state: "paused" })).toBe(true);
    expect(editResetsApproval({ state: "draft" })).toBe(false);
  });
  it("offers the shadow/act switch to management only, and only for a kind that has a mode", () => {
    expect(canSetMode({ state: "active", kind: "collections_followup" }, MANAGEMENT, KINDS)).toBe(true);
    expect(canSetMode({ state: "active", kind: "collections_followup" }, ICX_ADMIN, KINDS)).toBe(false);
    expect(canSetMode({ state: "active", kind: "briefing" }, MANAGEMENT, KINDS)).toBe(false);
    expect(canSetMode({ state: "cancelled", kind: "collections_followup" }, MANAGEMENT, KINDS)).toBe(false);
    expect(canSetMode({ state: "active", kind: "unknown" }, MANAGEMENT, KINDS)).toBe(false);
  });
  it("puts the shadow/act switch among a collections routine's buttons for management only, before Cancel", () => {
    expect(buttonsFor(COLL, MANAGEMENT, KINDS)).toEqual(["run", "pause", "mode", "cancel"]);
    expect(buttonsFor({ ...COLL, state: "draft" }, MANAGEMENT, KINDS)).toEqual(["approve", "mode", "cancel"]);
    expect(buttonsFor(COLL, ICX_ADMIN, KINDS)).toEqual(["pause", "cancel"]);
    expect(buttonsFor(S, MANAGEMENT, KINDS)).toEqual(["run", "pause", "cancel"]);
    expect(buttonsFor({ ...COLL, state: "cancelled" }, MANAGEMENT, KINDS)).toEqual([]);
    // the kinds not read yet: no switch rather than a switch the API may refuse
    expect(buttonsFor(COLL, MANAGEMENT, [])).toEqual(["run", "pause", "cancel"]);
  });
  it("warns before approve, resume and Run now that a routine in act mode opens missions itself, and only then", () => {
    const act = { ...COLL, mode: "act" as const };
    for (const a of ["approve", "resume", "run"] as const) {
      expect(warnsOfMissions(act, a, KINDS)).toBe(true);
      expect(warnsOfMissions(COLL, a, KINDS)).toBe(false); // shadow: reports only
      expect(warnsOfMissions({ ...S, mode: "act" }, a, KINDS)).toBe(false); // the briefing has no mode (stored as act)
    }
    for (const a of ["pause", "cancel", "mode"] as const) expect(warnsOfMissions(act, a, KINDS)).toBe(false);
    expect(warnsOfMissions(act, "approve", [])).toBe(false); // kinds not read yet: the mode switch's own question still says it
  });
  it("switches to the other mode, and only the switch sends a body", () => {
    expect(modeTarget({ mode: "shadow" })).toBe("act");
    expect(modeTarget({ mode: "act" })).toBe("shadow");
    expect(JSON.parse(actionBody({ mode: "shadow" }, "mode") ?? "")).toEqual({ mode: "act" });
    expect(JSON.parse(actionBody({ mode: "act" }, "mode") ?? "")).toEqual({ mode: "shadow" });
    for (const a of ["approve", "run", "pause", "resume", "cancel"] as const) expect(actionBody({ mode: "shadow" }, a)).toBeUndefined();
  });
  it("names the owner of a collections routine's missions, and says when they may no longer own missions", () => {
    const people = [{ id: "u5", name: "Mr. Fathi" }, { id: "u6", name: "Sara" }];
    expect(ownerOf(COLL, KINDS, people)).toEqual({ id: "u5", name: "Mr. Fathi", ok: true });
    expect(ownerOf(COLL, KINDS, [people[1]])).toEqual({ id: "u5", name: "", ok: false });
    expect(ownerOf(COLL, KINDS, null)).toBeNull(); // not read yet: no warning that may be wrong
    expect(ownerOf({ ...COLL, params: {} }, KINDS, people)).toBeNull();
    expect(ownerOf(S, KINDS, people)).toBeNull(); // the briefing has no owner
  });
  it("posts each button to its own address", () => {
    expect(actionPath(3, "approve")).toBe("/schedules/3/approve");
    expect(actionPath(3, "run")).toBe("/schedules/3/run");
    expect(actionPath(3, "mode")).toBe("/schedules/3/mode");
  });
  it("tells apart why a button was refused, by the status and the API's code", () => {
    expect(actionFailure(503, "routines_off")).toBe("off");
    expect(actionFailure(409, "paused")).toBe("paused");
    expect(actionFailure(409, "state")).toBe("conflict");
    expect(actionFailure(409, null)).toBe("conflict");
    expect(actionFailure(429, "too_soon")).toBe("tooSoon");
    expect(actionFailure(403, null)).toBe("forbidden");
    expect(actionFailure(404, null)).toBe("notFound");
    expect(actionFailure(422, "recipients_not_allowed")).toBe("bad");
    expect(actionFailure(500, null)).toBe("failed");
  });
  it("words a refusal by the API's code in the page's language, filling in who and how many", () => {
    const codes = en.reports.codes as Record<string, string>;
    const named = refusalOf({ detail: { code: "recipients_not_allowed", names: ["Sara", "Omar"] } });
    expect(named).toEqual({ code: "recipients_not_allowed", values: { code: "recipients_not_allowed", names: "Sara, Omar" }, text: null });
    expect(refusalText(named, codes)).toBe("These people may not receive it: Sara, Omar.");
    expect(refusalText(refusalOf({ detail: { code: "too_soon", minutes: 10 } }), codes)).toBe("Run now was used less than 10 minutes ago. Try again later.");
    expect(refusalText(refusalOf({ detail: { code: "limit", limit: 20 } }), codes)).toContain("20 routines");
    expect(refusalText(refusalOf({ detail: { code: "bad_params", message: "overdue_days must be between 1 and 365" } }), codes)).toBe("A setting was refused: overdue_days must be between 1 and 365");
  });
  it("keeps the API's own words when the page has none for the code, or there is no code", () => {
    const codes = en.reports.codes as Record<string, string>;
    expect(refusalText(refusalOf({ detail: { code: "brand_new", message: "Something new" } }), codes)).toBe("Something new");
    expect(refusalText(refusalOf({ detail: "Routine not found" }), codes)).toBe("Routine not found");
    expect(refusalText(refusalOf({ detail: [{ msg: "bad time" }, { msg: "bad day" }] }), codes)).toBe("bad time; bad day");
    expect(refusalText(refusalOf({ detail: "  " }), codes)).toBeNull();
    expect(refusalText(refusalOf(null), codes)).toBeNull();
  });
  it("has words for every code the routine routes send today", () => {
    const codes = en.reports.codes as Record<string, string>;
    for (const c of ["unknown_kind", "no_recipients", "too_many_recipients", "recipients_not_allowed", "bad_params", "limit", "cancelled", "kind_fixed",
      "state", "no_mode", "routines_off", "paused", "too_soon"]) expect(codes[c], c).toBeTruthy();
  });
});

describe("the routine list", () => {
  it("keeps the API's order and puts a routine cancelled since at the end", () => {
    const items = [{ ...S, id: 1 }, { ...S, id: 2, state: "cancelled" as const }, { ...S, id: 5 }, { ...S, id: 4, state: "cancelled" as const }];
    expect(routineOrder(items).map((s) => s.id)).toEqual([1, 5, 2, 4]);
    expect(liveCount(items)).toBe(2);
    expect(routineNo(12)).toBe("R-12");
  });
  it("colours a routine's state and a run's state", () => {
    expect(stateTone("active")).toBe("ok");
    expect(stateTone("draft")).toBe("warn");
    expect(stateTone("cancelled")).toBe("muted");
    expect(runTone("failed")).toBe("bad");
    expect(runTone("done")).toBe("ok");
    expect(runTone("skipped")).toBe("muted");
  });
  it("writes a run's counts in words, and a count it has no words for by its name, never dropping it", () => {
    const words = en.reports.runs.counts;
    expect(countsText({ recipients: 2, without_findings: 1 }, words, "en")).toBe("delivered to 2 people, 1 without the findings (not their role)");
    expect(countsText({ recipients: 1, something_new: 4 }, words, "en")).toBe("delivered to 1 person, something new 4");
    expect(countsText({}, words, "en")).toBe("");
    expect(countsText(null, words, "en")).toBe("");
  });
  it("words every skip reason of the contract, and shows an unknown one as it came", () => {
    const words = en.reports.runs.reasons as Record<string, string>;
    expect([...REASONS]).toEqual(["paused", "missed", "approver_not_allowed", "owner_not_allowed", "no_recipients", "not_active", "data_stale"]);
    for (const r of REASONS) expect(reasonText(r, words)).not.toBe(r);
    expect(reasonText("new_reason", words)).toBe("new_reason");
    expect(reasonText(null, words)).toBe("");
  });
});

describe("the form", () => {
  const V: ScheduleValues = { kind: "briefing", title: "  ", params: {}, weekdays: [0, 5, 6, 5], at_local: "07:30", recipients: ["u1", "u1", "u2"] };
  it("sends the days in week order once each, each recipient once, and leaves an empty title to the API", () => {
    expect(scheduleBody(V)).toEqual({ kind: "briefing", params: {}, weekdays: [5, 6, 0], at_local: "07:30", recipients: ["u1", "u2"] });
    expect(scheduleBody({ ...V, title: " Board pack " }).title).toBe("Board pack");
    expect(String(scheduleBody({ ...V, title: "x".repeat(200) }).title)).toHaveLength(120);
  });
  it("names the first thing that keeps it from being sent", () => {
    expect(formProblem(V)).toBeNull();
    expect(formProblem({ ...V, kind: "" })).toBe("kind");
    expect(formProblem({ ...V, weekdays: [] })).toBe("weekdays");
    expect(formProblem({ ...V, at_local: "7:3" })).toBe("time");
    expect(formProblem({ ...V, recipients: [] })).toBe("recipients");
  });
  it("checks a kind's settings before the recipients, in the form's order", () => {
    const C: ScheduleValues = { ...V, kind: "collections_followup", params: paramDefaults(KINDS[1]) };
    expect(formProblem(C, KINDS[1])).toBe("params"); // no owner yet
    expect(formProblem({ ...C, params: { ...C.params, owner_id: "u5" } }, KINDS[1])).toBeNull();
    expect(formProblem({ ...C, params: { ...C.params, owner_id: "u5" }, recipients: [] }, KINDS[1])).toBe("recipients");
    expect(formProblem({ ...C, at_local: "" }, KINDS[1])).toBe("time");
    expect(formProblem(C)).toBeNull(); // without the kind's description the API is the only check
  });
  it("names the setting that cannot be sent, and why", () => {
    const ok = { ...paramDefaults(KINDS[1]), owner_id: "u5" };
    expect(paramProblem(KINDS[1], ok)).toBeNull();
    const why = (params: Record<string, unknown>) => {
      const p = paramProblem(KINDS[1], { ...ok, ...params });
      return p ? [p.key, p.why] : null;
    };
    expect(why({ owner_id: null })).toEqual(["owner_id", "missing"]);
    expect(why({ owner_id: "" })).toEqual(["owner_id", "missing"]);
    expect(why({ overdue_days: null })).toEqual(["overdue_days", "missing"]); // emptied: the API would keep nothing in place of 30
    expect(why({ overdue_days: Number.NaN })).toEqual(["overdue_days", "number"]);
    expect(why({ overdue_days: "30" })).toEqual(["overdue_days", "number"]);
    expect(why({ overdue_days: 0 })).toEqual(["overdue_days", "low"]);
    expect(why({ max_missions: 51 })).toEqual(["max_missions", "high"]);
    expect(why({ min_amount_sar: 199.99 })).toBeNull(); // a value below the default is the manager's choice, within the bounds
    // a setting that is neither needed nor has a default may stay empty
    const loose: KindParam = { key: "note_days", type: "number", default: null, min: null, max: null, unit: null, source: "x", required: false };
    expect(paramProblem({ params: [loose] }, {})).toBeNull();
    expect(paramProblem(null, {})).toBeNull();
  });
  it("reads a number field: empty is no value, anything else its number", () => {
    expect(numberFromInput("")).toBeNull();
    expect(numberFromInput("  ")).toBeNull();
    expect(numberFromInput("30")).toBe(30);
    expect(numberFromInput("199.99")).toBe(199.99);
    expect(numberFromInput("abc")).toBeNaN();
  });
  it("offers the people who may own missions, keeping the owner already chosen, marked, when they no longer may", () => {
    const people = [{ id: "u5", name: "Mr. Fathi" }];
    expect(ownerChoices(people, "u5")).toEqual([{ id: "u5", name: "Mr. Fathi", ok: true }]);
    expect(ownerChoices(people, "u9")).toEqual([{ id: "u5", name: "Mr. Fathi", ok: true }, { id: "u9", name: "", ok: false }]);
    expect(ownerChoices(people, null)).toEqual([{ id: "u5", name: "Mr. Fathi", ok: true }]);
  });
  it("starts a new routine with its kind's defaults, and leaves a setting without one empty", () => {
    expect(paramDefaults(KINDS[0])).toEqual({});
    const coll = { params: [
      { key: "overdue_days", type: "number", default: 30, min: 1, max: 365, unit: "days", source: "ops/OPS_commands.md CMD-04", required: true },
      { key: "owner_id", type: "user", default: null, min: null, max: null, unit: null, source: "the routine's owner", required: true },
    ] };
    expect(paramDefaults(coll)).toEqual({ overdue_days: 30 });
    expect(paramDefaults(null)).toEqual({});
  });
  it("keeps a recipient who is no longer in the office's list, marked, so saving does not drop them silently", () => {
    const people = [{ id: "u1", name: "Mr. Naeem" }, { id: "u3", name: "Sara" }];
    const current = [{ id: "u1", name: "Mr. Naeem", ok: true }, { id: "u2", name: "Left", ok: false }];
    expect(recipientChoices(people, current)).toEqual([
      { id: "u1", name: "Mr. Naeem", ok: true }, { id: "u3", name: "Sara", ok: true }, { id: "u2", name: "Left", ok: false },
    ]);
  });
});

describe("the inbox", () => {
  const item = (id: string, created_at: string): InboxItem => ({ id, run_id: "r", schedule_id: 3, kind: "briefing", title: id, created_at, read_at: null });
  it("lists the newest report first", () => {
    const items = [item("a", "2026-12-17T04:30:00Z"), item("b", "2026-12-18T04:30:00Z"), item("c", "not a date")];
    expect(newestFirst(items).map((x) => x.id)).toEqual(["b", "a", "c"]);
  });
  it("opens only a UUID from the address", () => {
    expect(inboxId("0b6f1c9e-3a2d-4c11-9a0e-6f5a1b2c3d4e")).toBe("0b6f1c9e-3a2d-4c11-9a0e-6f5a1b2c3d4e");
    expect(inboxId("0B6F1C9E-3A2D-4C11-9A0E-6F5A1B2C3D4E")).toBe("0b6f1c9e-3a2d-4c11-9a0e-6f5a1b2c3d4e");
    for (const bad of ["12", "routines", "", null, undefined]) expect(inboxId(bad)).toBeNull();
  });
  it("draws a delivered briefing only when it carries the briefing", () => {
    expect(isBriefingReport({ kind: "briefing" })).toBe(false);
    expect(isBriefingReport({ kind: "collections_followup" })).toBe(false);
    expect(isBriefingReport(null)).toBe(false);
  });
});

describe("the delivered collections follow-up", () => {
  // as the contract's payload ("Payloads", collections_followup), frozen at run time
  const R: CollectionsReport = {
    kind: "collections_followup", mode: "shadow", params: { overdue_days: 30, min_amount_sar: 200, unmatched_hold_sar: 200, max_missions: 10 },
    as_of: "2026-12-19", data_time: "2026-12-19T06:10:00Z",
    summary: { customers_overdue: 74, made: 0, would_make: 10, already_followed: 4, unmatched_check: 3, below_min: 0, over_cap: 57 },
    rows: [
      { partner_id: 41, partner: "Al Noor", overdue_sar: 52300, invoices: 4, oldest_number: "00412", oldest_due: "2026-10-03", balance_sar: 52300, decision: "would_make", mission_id: null },
      { partner_id: 42, partner: "Silver Zone", overdue_sar: 9000, invoices: 2, oldest_number: "00500", oldest_due: "2026-11-01", balance_sar: 9000, decision: "already_followed", mission_id: 12 },
    ],
  };
  it("is drawn only when the payload carries its rows and its summary", () => {
    expect(isCollectionsReport(R)).toBe(true);
    expect(isCollectionsReport({ kind: "collections_followup" })).toBe(false);
    expect(isCollectionsReport({ ...R, kind: "briefing" } as unknown as CollectionsReport)).toBe(false);
    expect(isCollectionsReport(null)).toBe(false);
  });
  it("sums up what it would make in shadow mode, and what it made in act mode, leaving out the reasons no customer had", () => {
    const words = en.reports.runs.counts;
    expect(collectionsCounts(R)).toEqual({ customers_overdue: 74, would_make: 10, already_followed: 4, unmatched_check: 3, over_cap: 57 });
    expect(countsText(collectionsCounts(R), words, "en"))
      .toBe("74 customers overdue, would make 10 follow-ups, 4 already followed, 3 need an unmatched-payment check, 57 over the limit");
    const acted = { mode: "act" as const, summary: { ...R.summary, made: 1, would_make: 0, already_followed: 0, unmatched_check: 0, over_cap: 0, below_min: 12 } };
    expect(countsText(collectionsCounts(acted), words, "en")).toBe("74 customers overdue, made 1 follow-up, 12 under the minimum");
    // the main figure is said even at 0
    expect(collectionsCounts({ mode: "act", summary: { ...R.summary, customers_overdue: 0, made: 0, would_make: 0, already_followed: 0, unmatched_check: 0, over_cap: 0 } }))
      .toEqual({ customers_overdue: 0, made: 0 });
  });
  it("colours each decision, and an unknown one grey", () => {
    expect(DECISIONS).toEqual(["made", "would_make", "already_followed", "unmatched_check", "over_cap"]);
    expect(DECISIONS.map(decisionTone)).toEqual(["ok", "info", "muted", "warn", "muted"]);
    expect(decisionTone("something_new")).toBe("muted");
  });
  it("links a row to its mission and to the customer's statement, each only for a role that opens that page", () => {
    expect(rowLinks(R.rows[1], ["view_dashboards", "view_missions"])).toEqual({ mission: "/missions?m=12", statement: "/invoices/statement?partner_id=42" });
    expect(rowLinks(R.rows[0], ["view_dashboards", "view_missions"])).toEqual({ mission: null, statement: "/invoices/statement?partner_id=41" });
    expect(rowLinks(R.rows[1], ["view_dashboards"])).toEqual({ mission: null, statement: "/invoices/statement?partner_id=42" });
    expect(rowLinks({ partner_id: null as unknown as number, mission_id: 12 }, ["view_dashboards", "view_missions"])).toEqual({ mission: "/missions?m=12", statement: null });
    expect(missionPath(3)).toBe("/missions?m=3");
  });
});

describe("the words, in both languages", () => {
  for (const lang of ["en", "ar"] as const) {
    const t = dictionaries[lang];
    it(`${lang}: names every state, mode, button, run state, trigger and skip reason the API sends`, () => {
      for (const k of ["draft", "active", "paused", "cancelled"] as const) expect(t.reports.routines.states[k]).toBeTruthy();
      for (const k of ["shadow", "act"] as const) expect(t.reports.routines.modes[k]).toBeTruthy();
      for (const k of ["approve", "run", "pause", "resume", "cancel", "mode"] as const) {
        expect(t.reports.routines.actions[k]).toBeTruthy();
        expect(t.reports.routines.confirm[k]).toContain("{no}");
        expect(t.reports.routines.done[k]).toBeTruthy();
      }
      for (const k of ["running", "done", "skipped", "failed"] as const) expect(t.reports.runs.states[k]).toBeTruthy();
      for (const k of ["scheduled", "manual"] as const) expect(t.reports.runs.triggers[k]).toBeTruthy();
      for (const k of ["paused", "missed", "approver_not_allowed", "owner_not_allowed", "no_recipients", "not_active", "data_stale"] as const) expect(t.reports.runs.reasons[k]).toBeTruthy();
      expect(t.reports.routines.actWarning).toBeTruthy();
      expect(t.reports.days.short).toHaveLength(7);
      expect(t.reports.days.long).toHaveLength(7);
    });
    it(`${lang}: words the shadow/act switch both ways, and says the mode inside the question and the answer`, () => {
      const w = t.reports.routines;
      for (const m of ["shadow", "act"] as const) {
        expect(w.modeButton[m]).toBeTruthy();
        expect(w.modeName[m]).toBeTruthy();
        expect(w.modeEffect[m]).toBeTruthy();
      }
      expect(w.confirm.mode).toContain("{mode}");
      expect(w.done.mode).toContain("{mode}");
      expect(w.owner).toContain("{name}");
    });
    it(`${lang}: labels every setting of the collections follow-up, its units and every reason a setting is refused`, () => {
      const params = t.reports.params as Record<string, { label: string; hint: string } | undefined>;
      for (const p of COLL_PARAMS) {
        expect(params[p.key]?.label, p.key).toBeTruthy();
        expect(params[p.key]?.hint, p.key).toBeTruthy();
        if (p.unit) expect((t.reports.units as Record<string, string>)[p.unit], p.unit).toBeTruthy();
      }
      for (const k of ["missing", "person", "number", "low", "high"] as const) expect(t.reports.form.paramProblems[k]).toContain("{name}");
      expect(t.reports.form.paramProblems.low).toContain("{min}");
      expect(t.reports.form.paramProblems.high).toContain("{max}");
      expect(t.reports.form.paramSource).toContain("{source}");
      expect(t.reports.form.paramDefault).toContain("{value}");
    });
    it(`${lang}: words every decision, every summary count and the report's notes`, () => {
      const c = t.reports.collections;
      for (const d of DECISIONS) expect((c.decisions as Record<string, string>)[d], d).toBeTruthy();
      for (const k of ["customers_overdue", "made", "would_make", "already_followed", "unmatched_check", "over_cap", "below_min"]) {
        expect((t.reports.runs.counts as Record<string, unknown>)[k], k).toBeTruthy();
      }
      for (const k of ["{days}", "{min}", "{hold}", "{max}"]) expect(c.rules).toContain(k);
      expect(c.nothingSent).toBeTruthy();
      expect(c.asOf).toContain("{date}");
      expect(c.due).toContain("{date}");
      expect(c.balance).toContain("{amount}");
    });
    it(`${lang}: the control tower names both routine rows, fills the API's evidence keys and words every state of the Routines line`, () => {
      const ct = t.control;
      expect(ct.autonomy.actions.run_routines).toBeTruthy();
      expect(ct.autonomy.actions.routine_missions).toBeTruthy();
      // the keys vo-api app/control.py sends: run_routines {done, skipped, failed, since}, routine_missions {made, since}, both over 7 days
      for (const k of ["{done}", "{skipped}", "{failed}", "7"]) expect(ct.autonomy.ev.run_routines).toContain(k);
      for (const k of ["{made}", "7"]) expect(ct.autonomy.ev.routine_missions).toContain(k);
      for (const k of ["routines_ok", "routines_warn", "routines_bad", "routines_silent", "routines_off", "routines_unknown"] as const) expect(ct.health[k]).toBeTruthy();
      expect(ct.pauseConfirm.length).toBeGreaterThan(0);
    });
    it(`${lang}: the scheduler has a name on the activity pages, and a report has its kind in "Needs you"`, () => {
      expect(t.activity.nodes.scheduler).toBeTruthy();
      expect(t.activity.processes.routine).toBeTruthy();
      expect(t.office.kind.report).toBeTruthy();
      expect(t.permissions.caps.manage_routines).toBeTruthy();
      expect(t.permissions.caps.approve_routines).toBeTruthy();
    });
  }
  it("says the pause stops routines too (plans/routines-design.md, change 6)", () => {
    expect(en.control.pauseHelp).toMatch(/routines/);
    expect(en.control.pauseConfirm).toMatch(/routine/);
  });
});
