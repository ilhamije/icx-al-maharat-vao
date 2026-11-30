import { describe, expect, it } from "vitest";
import { ar } from "./i18n/ar";
import { en } from "./i18n/en";
import { AGENT_IDS, Sim, type EntryCode } from "./officeSim";
import { docShort, entryText, money, queueNote, queueTitle } from "./officeSimText";

const CODES: EntryCode[] = ["reading", "detail", "post", "appr", "exc", "human_ok_payment", "human_ok_other", "human_no", "human_resolved", "human_dismissed"];

describe.each([["en", en.office.sim], ["ar", ar.office.sim]] as const)("sample office text in %s", (_lang, s) => {
  it("has a name for every agent and every customer", () => {
    for (const id of AGENT_IDS) expect(s.agents[id].length).toBeGreaterThan(0);
    expect(s.customers).toHaveLength(8);
  });
  it("writes every entry code for every kind of document without a leftover {placeholder}", () => {
    for (const code of CODES) {
      for (const kind of AGENT_IDS) {
        const t = entryText(s, { code, p: { kind, amt: 4950, cust: 2, inv: "INV-0412", n: 5, dy: 41, what: "payment" } });
        expect(t.length).toBeGreaterThan(0);
        expect(t).not.toMatch(/[{}]/);
      }
    }
  });
  it("writes every queue item without a leftover {placeholder}", () => {
    const sim = new Sim(() => 0.5);
    const kinds = ["payment", "statement", "reminder", "exception"] as const;
    for (const kind of kinds) for (const from of AGENT_IDS) {
      const q = { id: 1, type: kind === "exception" ? ("exc" as const) : ("appr" as const), kind, cust: 1, amt: 5000, inv: "INV-1", by: from, from, time: "09:00", n: 3, dy: 40 };
      expect(queueNote(s, q)).not.toMatch(/[{}]/);
      expect(queueTitle(s, q)).not.toMatch(/[{}]/);
    }
    expect(sim.queue.length).toBeGreaterThan(0);
  });
  it("shows amounts with Latin digits and a thousands separator", () => {
    expect(money(4950)).toBe("4,950");
    expect(docShort(s, { kind: "slip", amt: 1450 })).toBe("1,450");
  });
});

describe("the same entry in both languages", () => {
  it("is a different sentence, with the same figures", () => {
    const e = { code: "post" as const, p: { kind: "slip" as const, amt: 4950, cust: 1, inv: "INV-0412" } };
    const a = entryText(en.office.sim, e);
    const b = entryText(ar.office.sim, e);
    expect(a).not.toBe(b);
    for (const t of [a, b]) expect(t).toContain("4,950");
    for (const t of [a, b]) expect(t).toContain("INV-0412");
  });
});
