import { describe, expect, it } from "vitest";
import { AGENT_IDS, MAX_INBOX, QUEUE_BLOCK, Sim, clockText } from "./officeSim";

// A small seeded generator: the same seed gives the same office, so a test can say what happens.
function seeded(seed: number) {
  let s = seed >>> 0;
  return () => {
    s = (Math.imul(s, 1664525) + 1013904223) >>> 0;
    return s / 4294967296;
  };
}
const run = (sim: Sim, seconds: number) => {
  for (let i = 0; i < seconds * 20; i++) sim.step(0.05);
};

describe("the sample office", () => {
  it("starts busy, with something on the wall, in the ledger, in the queue and in the inbox", () => {
    const sim = new Sim(seeded(1));
    expect(sim.audit.length).toBeGreaterThanOrEqual(3);
    expect(sim.ledger.length).toBeGreaterThan(0);
    expect(sim.queue.length).toBeGreaterThan(0);
    expect(sim.docs.some((d) => d.state === "inbox")).toBe(true);
    expect(sim.agents.map((a) => a.id)).toEqual([...AGENT_IDS]);
  });

  it("is deterministic for one seed and differs for another", () => {
    const a = new Sim(seeded(7));
    const b = new Sim(seeded(7));
    const c = new Sim(seeded(8));
    run(a, 60);
    run(b, 60);
    run(c, 60);
    const sig = (s: Sim) => s.audit.slice(0, 10).map((e) => `${e.who}:${e.code}:${e.p.cust}`).join("|");
    expect(sig(a)).toBe(sig(b));
    expect(sig(a)).not.toBe(sig(c));
  });

  it("never piles up documents: the inbox is capped and nothing leaks over a long run", () => {
    const sim = new Sim(seeded(3));
    for (let i = 0; i < 40; i++) {
      run(sim, 30);
      expect(sim.docs.filter((d) => d.state === "inbox" || d.state === "claimed").length).toBeLessThanOrEqual(MAX_INBOX);
      expect(sim.docs.length).toBeLessThanOrEqual(MAX_INBOX + AGENT_IDS.length);
    }
    expect(sim.sparks.length).toBeLessThan(20);
    expect(sim.audit.length).toBeLessThanOrEqual(40);
  });

  it("does the whole job: agents read, write and hand in, so the counters, the ledger and the queue move", () => {
    const sim = new Sim(seeded(5));
    const before = { posted: sim.posted, done: sim.agents.reduce((n, a) => n + a.stats.post + a.stats.appr + a.stats.exc, 0) };
    run(sim, 120);
    const done = sim.agents.reduce((n, a) => n + a.stats.post + a.stats.appr + a.stats.exc, 0);
    expect(done).toBeGreaterThan(before.done);
    expect(sim.posted).toBeGreaterThanOrEqual(before.posted);
    const codes = new Set(sim.audit.map((e) => e.code));
    expect(codes.has("reading") && codes.has("detail")).toBe(true);
    for (const q of sim.queue) expect(["appr", "exc"]).toContain(q.type);
  });

  it("only exceptions come from slips and bank lines: statements and reminders always go to approval", () => {
    const sim = new Sim(seeded(11));
    run(sim, 600);
    for (const q of sim.queue) if (q.from === "stmt" || q.from === "rem") expect(q.type).toBe("appr");
    const stmt = sim.agents.find((a) => a.id === "stmt")!;
    const rem = sim.agents.find((a) => a.id === "rem")!;
    expect(stmt.stats.exc + rem.stats.exc + stmt.stats.post + rem.stats.post).toBe(0); // they never post and never flag, however long the day
  });
});

describe("the sample queue", () => {
  it("approving a payment posts it to the ledger and writes the person's name on the wall", () => {
    const sim = new Sim(seeded(2));
    sim.queue = [{ id: 500, type: "appr", kind: "payment", cust: 1, amt: 4200, inv: "INV-0999", by: "slip", from: "slip", time: "09:00", n: 0, dy: 0 }];
    const posted = sim.posted;
    expect(sim.resolve(500, "ok", "Layla")).toBe(true);
    expect(sim.queue).toHaveLength(0);
    expect(sim.ledger[0]).toMatchObject({ inv: "INV-0999", amt: 4200, from: "human" });
    expect(sim.posted).toBe(posted + 1);
    run(sim, 2);
    expect(sim.audit.find((e) => e.code === "human_ok_payment")).toMatchObject({ who: "human", name: "Layla" });
  });

  it("rejecting posts nothing, and resolving an unknown item changes nothing", () => {
    const sim = new Sim(seeded(2));
    sim.queue = [{ id: 501, type: "appr", kind: "statement", cust: 0, amt: 0, inv: "", by: "stmt", from: "stmt", time: "09:00", n: 4, dy: 0 }];
    const posted = sim.posted;
    expect(sim.resolve(501, "no", "Layla")).toBe(true);
    expect(sim.posted).toBe(posted);
    expect(sim.resolve(12345, "ok", "Layla")).toBe(false);
  });

  it("statements and reminders wait while the queue is full", () => {
    const sim = new Sim(seeded(4));
    const stmt = sim.agents.find((a) => a.id === "stmt")!;
    const slip = sim.agents.find((a) => a.id === "slip")!;
    sim.queue = Array.from({ length: QUEUE_BLOCK }, (_, i) => ({ id: 700 + i, type: "appr" as const, kind: "payment" as const, cust: 0, amt: 100, inv: "x", by: "slip" as const, from: "slip" as const, time: "09:00", n: 0, dy: 0 }));
    expect(sim.blocked(stmt)).toBe(true);
    expect(sim.blocked(slip)).toBe(false);
  });
});

describe("the clock", () => {
  it("writes HH:MM:SS", () => {
    expect(clockText(9 * 3600 + 12 * 60 + 5)).toBe("09:12:05");
    expect(clockText(25 * 3600)).toBe("01:00:00");
  });
});
