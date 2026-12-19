import { describe, expect, it } from "vitest";
import { NO_FILTERS, TEXT_MAX, decisionDraftOf, filterDecisions, officeDay, type Decision } from "./decisions";
import type { Message } from "./messenger";

const base: Decision = {
  id: 1, text: "Hold large Grohe quotes until customs release.", decided_by: { id: "u1", name: "Naeem" }, decided_on: "2026-12-17", standing: false,
  context: "Monday meeting", mission: null, message: null, recorded_by: "Khalid", recorded_at: "2026-12-17T08:00:00Z", withdrawn: null,
};
const log: Decision[] = [
  base,
  { ...base, id: 2, text: "Cash expense requests need no VAT handling.", standing: true, decided_by: { id: "u2", name: "Muhammad" }, context: null },
  { ...base, id: 3, text: "Pause Al-Rawabi reminders.", mission: { id: 12, title: "Call Al-Rawabi" }, withdrawn: { at: "2026-12-18T09:00:00Z", by: "Khalid", reason: "Paid" } },
];
const ids = (xs: Decision[]) => xs.map((x) => x.id);

describe("the decision log", () => {
  it("shows what is in force by default; standing rules, withdrawn ones and all on request", () => {
    expect(ids(filterDecisions(log, NO_FILTERS))).toEqual([1, 2]);
    expect(ids(filterDecisions(log, { ...NO_FILTERS, show: "standing" }))).toEqual([2]);
    expect(ids(filterDecisions(log, { ...NO_FILTERS, show: "withdrawn" }))).toEqual([3]);
    expect(ids(filterDecisions(log, { ...NO_FILTERS, show: "all" }))).toEqual([1, 2, 3]);
  });
  it("a withdrawn standing rule is no standing rule any more", () => {
    const xs = [{ ...log[1], withdrawn: { at: "2026-12-18T09:00:00Z", by: "K", reason: "r" } }];
    expect(filterDecisions(xs, { ...NO_FILTERS, show: "standing" })).toEqual([]);
  });
  it("finds the words, the context, the D-number and the mission, and filters by who decided", () => {
    const all = { ...NO_FILTERS, show: "all" as const };
    expect(ids(filterDecisions(log, { ...all, q: "grohe" }))).toEqual([1]);
    expect(ids(filterDecisions(log, { ...all, q: "monday" }))).toEqual([1, 3]);
    expect(ids(filterDecisions(log, { ...all, q: "D-2" }))).toEqual([2]);
    expect(ids(filterDecisions(log, { ...all, q: "m-12" }))).toEqual([3]);
    expect(ids(filterDecisions(log, { ...all, q: "rawabi" }))).toEqual([3]);
    expect(ids(filterDecisions(log, { ...all, by: "u2" }))).toEqual([2]);
  });
  it("dates a moment by the office's day (Riyadh), not the browser's", () => {
    expect(officeDay("2026-12-18T21:30:00Z")).toBe("2026-12-19"); // 00:30 in Riyadh
    expect(officeDay("2026-12-18T20:59:00Z")).toBe("2026-12-18");
  });
  it("fills a decision from a message: its words, its writer, its day, the link", () => {
    const msg = { id: 7, body: "  Hold the quotes until customs.  ", author: { id: "u1", name: "Naeem" }, created_at: "2026-12-18T22:00:00Z" } as Message;
    expect(decisionDraftOf(msg)).toEqual({ text: "Hold the quotes until customs.", decided_by: "u1", decided_on: "2026-12-19", message_id: 7 });
    const long = { ...msg, body: `Hold the quotes. ${"x".repeat(TEXT_MAX)}` } as Message;
    expect(decisionDraftOf(long).text).toBe("Hold the quotes.");
  });
});
