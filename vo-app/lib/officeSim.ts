// The SAMPLE office: a small simulation of a busy accounting office (documents arrive, agents read them, write drafts, hand them to the ledger or to
// the approval desk, and every step is written on the audit wall). It is invented. It is shown only on a demo instance (the API says so), always with
// a "sample" mark, and it never touches the real activity or the real queue. No text is stored here: entries carry a code and parameters, so the screen
// can write them in the language of the page.

export type AgentId = "slip" | "recon" | "stmt" | "rem";
export const AGENT_IDS: readonly AgentId[] = ["slip", "recon", "stmt", "rem"];
export type Outcome = "post" | "appr" | "exc";
export type AgentShape = "circle" | "triangle" | "square" | "diamond";
export type AgentPhase = "idle" | "toInbox" | "carry" | "read" | "write" | "deliver";
type DocState = "inbox" | "claimed" | "carried" | "reading" | "flying" | "gone";

export const DESK_W = 244;
export const DESK_H = 202; // the zones are laid out on one 16-unit gap: inbox 20-160, desks 176-420 and 436-680, ledger 696-980; rows 40-242 and 258-460
export const DESKS: Record<AgentId, { x: number; y: number }> = {
  slip: { x: 176, y: 40 },
  recon: { x: 436, y: 40 },
  stmt: { x: 176, y: 258 },
  rem: { x: 436, y: 258 },
};
export const TARGET: Record<Outcome, { x: number; y: number }> = { post: { x: 838, y: 150 }, appr: { x: 838, y: 385 }, exc: { x: 838, y: 385 } };
export const LINE_END: Record<Outcome, { x: number; y: number }> = { post: { x: 696, y: 150 }, appr: { x: 696, y: 385 }, exc: { x: 696, y: 385 } };
export const WALL_IN = { x: 300, y: 482 };
export const INBOX_X = 52;
export const MAX_INBOX = 9;
export const QUEUE_BLOCK = 7; // with this many items waiting, statements and reminders stop taking work
export const CUSTOMERS = 8; // the names live in the dictionaries, by index

const SHAPES: Record<AgentId, AgentShape> = { slip: "circle", recon: "triangle", stmt: "square", rem: "diamond" };

export type Doc = {
  id: number; kind: AgentId; cust: number; amt: number; inv: string; n: number; dy: number;
  state: DocState; x: number; y: number; s: number; agent: AgentId | null; outcome: Outcome | null;
  t: number; fx: number; fy: number; tx: number; ty: number;
};

export type SimAgent = {
  id: AgentId; shape: AgentShape; hx: number; hy: number; x: number; y: number; phase: AgentPhase;
  cool: number; prog: number; t: number; dur: number; doc: Doc | null; stats: { post: number; appr: number; exc: number };
  phaseOffset: number; lx: number; ly: number; tlx: number; tly: number; asleep: boolean;
};

export type EntryCode =
  | "reading" | "detail" | "post" | "appr" | "exc"
  | "human_ok_payment" | "human_ok_other" | "human_no" | "human_resolved" | "human_dismissed";
export type EntryParams = { kind?: AgentId; amt?: number; cust?: number; inv?: string; n?: number; dy?: number; what?: string };
export type Entry = { id: number; t: string; who: AgentId | "human"; name: string; code: EntryCode; p: EntryParams };

export type QItem = {
  id: number; type: "appr" | "exc"; kind: "payment" | "statement" | "reminder" | "exception"; cust: number; amt: number; inv: string;
  by: AgentId; time: string; n: number; dy: number; from: AgentId;
};
export type LedgerRow = { inv: string; amt: number; cust: number; from: AgentId | "human" };
export type Spark = { sx: number; sy: number; x: number; y: number; tx: number; ty: number; t: number; dur: number; color: string; entry: Omit<Entry, "id" | "t"> };

export const clockText = (s: number): string => {
  const n = Math.floor(s);
  return [Math.floor(n / 3600) % 24, Math.floor((n % 3600) / 60), n % 60].map((v) => String(v).padStart(2, "0")).join(":");
};

const ease = (t: number) => (t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2);

function moveToward(o: { x: number; y: number }, tx: number, ty: number, sp: number, dt: number): boolean {
  const dx = tx - o.x;
  const dy = ty - o.y;
  const d = Math.hypot(dx, dy);
  if (d <= sp * dt) {
    o.x = tx;
    o.y = ty;
    return true;
  }
  o.x += (dx / d) * sp * dt;
  o.y += (dy / d) * sp * dt;
  return false;
}

export class Sim {
  clock = 9 * 3600 + 12 * 60;
  posted = 21;
  docs: Doc[] = [];
  sparks: Spark[] = [];
  audit: Entry[] = []; // newest first
  queue: QItem[] = [];
  ledger: LedgerRow[] = [];
  agents: SimAgent[];
  private docSeq = 4800;
  private qSeq = 100;
  private entrySeq = 0;
  private spawnT = 0.4;
  private autoT = 16;
  private rng: () => number;

  constructor(rng: () => number = Math.random) {
    this.rng = rng;
    this.agents = AGENT_IDS.map((id, i) => ({
      id, shape: SHAPES[id], hx: DESKS[id].x + DESK_W / 2, hy: DESKS[id].y + 90, x: DESKS[id].x + DESK_W / 2, y: DESKS[id].y + 90, phase: "idle",
      cool: 0.3 + i * 0.5, prog: 0, t: 0, dur: 1, doc: null, stats: { post: [9, 7, 0, 0][i], appr: [2, 1, 4, 2][i], exc: [1, 2, 0, 0][i] },
      phaseOffset: i * 1.7, lx: 0, ly: 0, tlx: 0, tly: 0, asleep: false,
    }));
    this.ledger = [
      { inv: "INV-0391", amt: 2300, cust: 6, from: "recon" }, { inv: "INV-0388", amt: 1150, cust: 1, from: "slip" },
      { inv: "INV-0386", amt: 6400, cust: 4, from: "recon" }, { inv: "INV-0384", amt: 900, cust: 5, from: "slip" },
    ];
    this.queue = [
      { id: 98, type: "appr", kind: "payment", cust: 2, amt: 4200, inv: "INV-0397", by: "slip", from: "slip", time: "09:05", n: 0, dy: 0 },
      { id: 99, type: "exc", kind: "exception", cust: 3, amt: 5000, inv: "INV-0401", by: "recon", from: "recon", time: "09:08", n: 0, dy: 0 },
    ];
    this.audit = [
      { id: -1, t: "09:11:52", who: "recon", name: "", code: "exc", p: { kind: "recon", cust: 3, amt: 5000 } },
      { id: -2, t: "09:11:20", who: "slip", name: "", code: "post", p: { kind: "slip", cust: 1, amt: 1150, inv: "INV-0388" } },
      { id: -3, t: "09:10:41", who: "stmt", name: "", code: "appr", p: { kind: "stmt", cust: 6 } },
    ];
    (["slip", "slip", "recon", "stmt", "slip"] as AgentId[]).forEach((k) => this.makeDoc(k));
    for (let i = 0; i < 200; i++) this.step(0.05); // start mid-day, so the first picture is already busy
  }

  private rnd(a: number, b: number): number {
    return a + this.rng() * (b - a);
  }

  private makeDoc(kind: AgentId): Doc {
    const d: Doc = {
      id: ++this.docSeq, kind, cust: Math.floor(this.rnd(0, CUSTOMERS)), amt: Math.round(this.rnd(3, 90)) * 100 + [0, 0, 50, 150][Math.floor(this.rnd(0, 4))],
      inv: "INV-0" + Math.floor(this.rnd(380, 460)), n: Math.floor(this.rnd(3, 9)), dy: Math.floor(this.rnd(31, 75)),
      state: "inbox", x: -14, y: 92, s: 1, agent: null, outcome: null, t: 0, fx: 0, fy: 0, tx: 0, ty: 0,
    };
    this.docs.push(d);
    return d;
  }

  private spawn(): void {
    const inb = this.docs.filter((d) => d.state === "inbox" || d.state === "claimed");
    if (inb.length >= MAX_INBOX) return;
    const blocked = this.queue.length >= QUEUE_BLOCK;
    const weights: [AgentId, number][] = [["slip", 0.38], ["recon", 0.32], ["stmt", blocked ? 0 : 0.16], ["rem", blocked ? 0 : 0.1]];
    const w = weights.map(([k, v]): [AgentId, number] => [k, inb.filter((d) => d.kind === k).length >= 4 ? 0 : v]);
    const total = w.reduce((s, [, v]) => s + v, 0);
    if (!total) return;
    let r = this.rng() * total;
    let kind = w[0][0];
    for (const [k, v] of w) {
      r -= v;
      if (r <= 0) {
        kind = k;
        break;
      }
    }
    this.makeDoc(kind);
  }

  private decide(d: Doc): Outcome {
    const r = this.rng();
    if (d.kind === "slip") return r < 0.68 ? "post" : r < 0.86 ? "appr" : "exc";
    if (d.kind === "recon") return r < 0.6 ? "post" : r < 0.78 ? "appr" : "exc";
    return "appr";
  }

  // Every entry flies as a spark from where it happened to the audit wall, and is written there when it lands.
  private log(who: AgentId | "human", name: string, code: EntryCode, p: EntryParams): void {
    const a = this.agents.find((x) => x.id === who);
    const from = a ? { x: a.x, y: a.y } : { x: 855, y: 385 };
    this.sparks.push({
      sx: from.x, sy: from.y, x: from.x, y: from.y, tx: WALL_IN.x + this.rnd(-80, 80), ty: WALL_IN.y, t: 0, dur: 0.75,
      color: a ? `var(--c-${a.id})` : "var(--text)", entry: { who, name, code, p },
    });
  }

  blocked(a: SimAgent): boolean {
    return (a.id === "stmt" || a.id === "rem") && this.queue.length >= QUEUE_BLOCK;
  }

  private params(d: Doc): EntryParams {
    return { kind: d.kind, amt: d.amt, cust: d.cust, inv: d.inv, n: d.n, dy: d.dy };
  }

  private updateAgent(a: SimAgent, dt: number): void {
    const d = a.doc;
    const look = (dx: number, dy: number) => {
      const n = Math.hypot(dx, dy);
      a.tlx = n ? dx / n : 0;
      a.tly = n ? dy / n : 0;
    };
    switch (a.phase) {
      case "idle": {
        a.cool -= dt;
        look(0, 0);
        if (a.cool <= 0) {
          const nd = this.docs.find((x) => x.state === "inbox" && x.kind === a.id);
          if (nd) {
            nd.state = "claimed";
            nd.agent = a.id;
            a.doc = nd;
            a.phase = "toInbox";
          }
        }
        moveToward(a, a.hx, a.hy, 120, dt);
        break;
      }
      case "toInbox":
        if (!d) break;
        look(176 - a.x, d.y - a.y);
        if (moveToward(a, 176, d.y, 240, dt)) {
          d.state = "carried";
          a.phase = "carry";
        }
        break;
      case "carry":
        if (!d) break;
        d.x = a.x + 24;
        d.y = a.y - 22;
        look(a.hx - a.x, a.hy - a.y);
        if (moveToward(a, a.hx, a.hy, 240, dt)) {
          a.phase = "read";
          a.t = 0;
          a.dur = this.rnd(2.4, 3.6);
          d.state = "reading";
          this.log(a.id, "", "reading", this.params(d));
        }
        break;
      case "read":
        if (!d) break;
        a.t += dt;
        a.prog = 0.5 * Math.min(1, a.t / a.dur);
        look(1, 0.1);
        if (a.t >= a.dur) {
          this.log(a.id, "", "detail", this.params(d));
          d.outcome = this.decide(d);
          a.phase = "write";
          a.t = 0;
          a.dur = this.rnd(1.3, 2);
        }
        break;
      case "write": {
        if (!d || !d.outcome) break;
        a.t += dt;
        a.prog = 0.5 + 0.5 * Math.min(1, a.t / a.dur);
        const le = LINE_END[d.outcome];
        look(le.x - a.x, le.y - a.y);
        if (a.t >= a.dur) {
          a.phase = "deliver";
          d.state = "flying";
          d.t = 0;
          d.fx = d.x;
          d.fy = d.y;
          d.tx = TARGET[d.outcome].x;
          d.ty = TARGET[d.outcome].y;
        }
        break;
      }
      default:
        break;
    }
  }

  private finish(d: Doc): void {
    const a = this.agents.find((x) => x.id === d.agent);
    if (!a || !d.outcome) return;
    const o = d.outcome;
    if (o === "post") {
      this.ledger.unshift({ inv: d.inv, amt: d.amt, cust: d.cust, from: a.id });
      this.ledger.length = Math.min(this.ledger.length, 6);
      this.posted++;
      a.stats.post++;
    } else {
      const kind: QItem["kind"] = o === "exc" ? "exception" : d.kind === "stmt" ? "statement" : d.kind === "rem" ? "reminder" : "payment";
      this.queue.push({ id: ++this.qSeq, type: o === "exc" ? "exc" : "appr", kind, cust: d.cust, amt: d.amt, inv: d.inv, by: a.id, from: a.id,
        time: clockText(this.clock).slice(0, 5), n: d.n, dy: d.dy });
      if (o === "exc") a.stats.exc++;
      else a.stats.appr++;
    }
    this.log(a.id, "", o, this.params(d));
    a.phase = "idle";
    a.cool = this.rnd(0.5, 1.4);
    a.doc = null;
    a.prog = 0;
  }

  private updateDoc(d: Doc, dt: number, idx: number): void {
    if (d.state === "inbox" || d.state === "claimed") {
      const k = 1 - Math.exp(-8 * dt);
      d.x += (INBOX_X - d.x) * k;
      d.y += (92 + idx * 38 - d.y) * k;
      d.s += (1 - d.s) * k;
    } else if (d.state === "carried") {
      d.s += (1 - d.s) * (1 - Math.exp(-10 * dt));
    } else if (d.state === "reading") {
      const a = this.agents.find((x) => x.id === d.agent);
      if (!a) return;
      const k = 1 - Math.exp(-9 * dt);
      d.x += (a.x + 58 - d.x) * k;
      d.y += (a.y + 2 - d.y) * k;
      d.s += (1.6 - d.s) * k;
    } else if (d.state === "flying") {
      d.t += dt / 0.9;
      const p = ease(Math.min(1, d.t));
      d.x = d.fx + (d.tx - d.fx) * p;
      d.y = d.fy + (d.ty - d.fy) * p - Math.sin(Math.PI * p) * 26;
      d.s = 1.6 - 0.9 * p;
      if (d.t >= 1) {
        d.state = "gone";
        this.finish(d);
      }
    }
  }

  step(dt: number): void {
    this.clock += dt * 3;
    this.spawnT -= dt;
    if (this.spawnT <= 0) {
      this.spawn();
      this.spawnT = this.rnd(1.8, 3.4);
    }
    this.autoT -= dt;
    if (this.autoT <= 0) {
      this.autoApprove();
      this.autoT = this.rnd(18, 30);
    }
    for (const a of this.agents) this.updateAgent(a, dt);
    const inb = this.docs.filter((d) => d.state === "inbox" || d.state === "claimed");
    for (const d of this.docs) this.updateDoc(d, dt, inb.indexOf(d));
    this.docs = this.docs.filter((d) => d.state !== "gone");
    for (const s of this.sparks) {
      s.t += dt / s.dur;
      const p = ease(Math.min(1, s.t));
      s.x = s.sx + (s.tx - s.sx) * p;
      s.y = s.sy + (s.ty - s.sy) * p - Math.sin(Math.PI * p) * 30;
    }
    const landed = this.sparks.filter((s) => s.t >= 1);
    this.sparks = this.sparks.filter((s) => s.t < 1);
    for (const s of landed) {
      this.audit.unshift({ id: ++this.entrySeq, t: clockText(this.clock), ...s.entry });
      if (this.audit.length > 40) this.audit.length = 40;
    }
    for (const a of this.agents) {
      a.asleep = a.phase === "idle" && a.cool <= 0 && !this.docs.some((d) => d.state === "inbox" && d.kind === a.id);
      a.lx += (a.tlx - a.lx) * 0.15;
      a.ly += (a.tly - a.ly) * 0.15;
    }
  }

  // The person at the screen decides an item of the sample queue. The agents never decide.
  resolve(id: number, act: "ok" | "no", name: string): boolean {
    const i = this.queue.findIndex((q) => q.id === id);
    if (i < 0) return false;
    const q = this.queue.splice(i, 1)[0];
    const p: EntryParams = { kind: q.from, amt: q.amt, cust: q.cust, inv: q.inv, what: q.kind };
    if (q.type === "exc") {
      this.log("human", name, act === "ok" ? "human_resolved" : "human_dismissed", p);
    } else if (act === "ok") {
      if (q.kind === "payment") {
        this.ledger.unshift({ inv: q.inv, amt: q.amt, cust: q.cust, from: "human" });
        this.ledger.length = Math.min(this.ledger.length, 6);
        this.posted++;
        this.log("human", name, "human_ok_payment", p);
      } else {
        this.log("human", name, "human_ok_other", p);
      }
    } else {
      this.log("human", name, "human_no", p);
    }
    return true;
  }

  private autoApprove(): void {
    if (this.queue.length <= 4) return;
    const q = this.queue.find((x) => x.type === "appr");
    if (q) this.resolve(q.id, "ok", "Omar"); // a colleague works the queue too, so the sample never fills up
  }
}
