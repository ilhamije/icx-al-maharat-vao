import { describe, expect, it } from "vitest";
import { COLUMNS, NO_FILTERS, SOURCES, STATUSES, byPerson, filterMissions, filtering, fromLocalInput, moveNeeds, reopensRoutine, routineOf, tally, titleFrom, toLocalInput, wingOf, type Mission } from "./missions";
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
  it("knows where a mission came from, a routine and a messenger message included (2026-12-18, 2026-12-19)", () => {
    expect(SOURCES).toEqual(["manual", "chat", "finding", "routine", "message"]);
  });
  it("names the routine that opened a mission only when it came from a routine that still exists", () => {
    expect(routineOf(m(1, { source: "routine", schedule_id: 7 }))).toBe(7);
    expect(routineOf(m(1, { source: "routine", schedule_id: null }))).toBeNull(); // its routine was deleted (ON DELETE SET NULL)
    expect(routineOf(m(1, { source: "routine" }))).toBeNull(); // an API that does not send it yet
    expect(routineOf(m(1, { source: "manual", schedule_id: 7 }))).toBeNull();
  });
  it("tells a reopened routine mission apart, whose refusal may mean a newer follow-up is open", () => {
    expect(reopensRoutine({ source: "routine", status: "done" }, "in_progress")).toBe(true);
    expect(reopensRoutine({ source: "routine", status: "cancelled" }, "inbox")).toBe(true);
    expect(reopensRoutine({ source: "routine", status: "done" }, "cancelled")).toBe(false); // still closed
    expect(reopensRoutine({ source: "routine", status: "in_progress" }, "waiting")).toBe(false);
    expect(reopensRoutine({ source: "manual", status: "done" }, "in_progress")).toBe(false);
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
      for (const s of SOURCES) expect(t.source[s]).toBeTruthy();
      expect(t.routineNote).toBeTruthy();
      expect(t.reopenConflict).toBeTruthy();
    }
  });
});

describe("missions by person", () => {
  const khalid = { id: "u1", name: "Khalid" };
  const faisal = { id: "u2", name: "Faisal" };
  const amal = { id: "u3", name: "Amal" };
  const gone = { id: "u9", name: "Former colleague" }; // owns a mission but is no longer in the people list

  it("puts the person with the most overdue missions first and missions without an owner last", () => {
    const { groups } = byPerson([
      m(1, { owner: khalid }), m(2, { owner: khalid }), m(3, { owner: khalid }),
      m(4, { owner: faisal, clock: "overdue" }),
      m(5),
    ], [khalid, faisal, amal]);
    expect(groups.map((g) => g.person?.name ?? null)).toEqual(["Faisal", "Khalid", null]);
    expect(groups[0]).toMatchObject({ late: 1, waiting: 0, blocked: 0 });
  });
  it("orders a person's open missions overdue first, then by due date, undated last", () => {
    const { groups } = byPerson([
      m(1, { owner: khalid }),
      m(2, { owner: khalid, due_at: "2026-12-22T09:00:00Z", clock: "ok" }),
      m(3, { owner: khalid, due_at: "2026-12-20T09:00:00Z", clock: "half" }),
      m(4, { owner: khalid, due_at: "2026-12-25T09:00:00Z", clock: "escalated" }),
      m(5, { owner: khalid, due_at: "2026-12-18T09:00:00Z", clock: "overdue" }),
    ], [khalid]);
    expect(groups[0].open.map((x) => x.id)).toEqual([4, 5, 3, 2, 1]);
  });
  it("keeps closed missions apart, newest first, and counts only open ones", () => {
    const { groups, idle } = byPerson([
      m(1, { owner: amal, status: "done", closed_at: "2026-12-10T09:00:00Z", clock: "overdue" }),
      m(2, { owner: amal, status: "cancelled", closed_at: "2026-12-15T09:00:00Z" }),
    ], [khalid, amal]);
    expect(groups[0].open).toEqual([]);
    expect(groups[0].closed.map((x) => x.id)).toEqual([2, 1]);
    expect(groups[0].late).toBe(0);
    expect(idle.map((p) => p.name)).toEqual(["Khalid", "Amal"]); // nothing open: both are free
  });
  it("gives an owner outside the people list a group, so no mission is hidden", () => {
    const { groups, idle } = byPerson([m(1, { owner: gone, status: "waiting", blocked_reason: "x" })], [khalid]);
    expect(groups.map((g) => g.person)).toEqual([gone]);
    expect(groups[0]).toMatchObject({ waiting: 1, blocked: 1 });
    expect(idle).toEqual([khalid]);
  });
  it("has no groups for an empty board", () => {
    expect(byPerson([], [khalid])).toEqual({ groups: [], idle: [khalid] });
  });
});
