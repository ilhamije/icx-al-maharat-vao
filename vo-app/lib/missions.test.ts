import { describe, expect, it } from "vitest";
import { COLUMNS, NO_FILTERS, STATUSES, filterMissions, filtering, fromLocalInput, moveNeeds, tally, titleFrom, toLocalInput, wingOf, type Mission } from "./missions";
import { dictionaries } from "./i18n";

const m = (id: number, x: Partial<Mission> = {}): Mission => ({
  id, title: `Mission ${id}`, department: "coll", status: "inbox", blocked_reason: null, owner: null, source: "manual", reference: null, due_at: null,
  clock: "none", created_at: "2026-12-16T08:00:00Z", closed_at: null, ...x,
});

describe("the board", () => {
  it("has the scope's six columns, and cancelled only in the list", () => {
    expect(COLUMNS).toEqual(["inbox", "planned", "in_progress", "waiting", "in_review", "done"]);
    expect(STATUSES.at(-1)).toBe("cancelled");
  });
  it("asks for evidence before done and a reason before cancelled, nothing else", () => {
    expect(STATUSES.map(moveNeeds)).toEqual([null, null, null, null, null, "evidence", "reason"]);
  });
  it("counts only open missions", () => {
    const items = [m(1, { clock: "overdue" }), m(2, { clock: "escalated", blocked_reason: "x" }), m(3, { status: "waiting" }), m(4, { status: "done" })];
    expect(tally(items)).toEqual({ open: 3, late: 2, blocked: 1, waiting: 1 });
  });
  it("colours a department it does not know instead of failing", () => {
    expect(wingOf("coll")).toBe("rev");
    expect(wingOf("new-room")).toBe("plat");
  });
});

describe("filters", () => {
  const items = [m(1, { owner: { id: "a", name: "A" }, reference: "INV/7" }), m(2, { department: "sales", clock: "overdue" }), m(12)];
  const ids = (f: Partial<typeof NO_FILTERS>) => filterMissions(items, { ...NO_FILTERS, ...f }).map((x) => x.id);
  it("by person, nobody, department and lateness", () => {
    expect(ids({})).toEqual([1, 2, 12]);
    expect(ids({ owner: "a" })).toEqual([1]);
    expect(ids({ owner: "none" })).toEqual([2, 12]);
    expect(ids({ department: "sales" })).toEqual([2]);
    expect(ids({ late: true })).toEqual([2]);
  });
  it("by words in the title, the reference or the number", () => {
    expect(ids({ q: "inv/" })).toEqual([1]);
    expect(ids({ q: "m-12" })).toEqual([12]);
    expect(filtering({ ...NO_FILTERS, q: "  " })).toBe(false);
  });
});

describe("times and titles", () => {
  it("a time goes to the input and back to the same moment", () => {
    const iso = "2026-12-20T07:30:00.000Z";
    expect(fromLocalInput(toLocalInput(iso))).toBe(iso);
    expect(toLocalInput(null)).toBe("");
    expect(fromLocalInput("")).toBeNull();
    expect(fromLocalInput("nonsense")).toBeNull();
  });
  it("a long question becomes a title that fits", () => {
    expect(titleFrom("  Who owes\n us most? ")).toBe("Who owes us most?");
    expect(titleFrom("word ".repeat(80)).length).toBeLessThanOrEqual(200);
  });
});

describe("words", () => {
  it("every status, clock and source has its word in both languages", () => {
    for (const lang of ["ar", "en"] as const) {
      const t = dictionaries[lang].missions;
      for (const s of STATUSES) expect(t.status[s]).toBeTruthy();
      for (const c of ["half", "overdue", "escalated"] as const) expect(t.clock[c]).toBeTruthy();
      for (const s of ["manual", "chat", "finding"] as const) expect(t.source[s]).toBeTruthy();
    }
  });
});
