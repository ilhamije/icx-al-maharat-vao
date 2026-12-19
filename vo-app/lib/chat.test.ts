import { describe, expect, it } from "vitest";
import { columnsOf, dataNote, formatSeconds, groupKind, OPEN_SPEND, periodOf, sessionLabel, sourceText, spendMessageKey, spendRefusal, toolTarget, turnsFrom, withAction, type Evidence, type ProposedAction, type Turn } from "./chat";

describe("a stored conversation", () => {
  const data = { state: "ok" as const, data_time: null };
  it("comes back as turns, with the figures of each stored answer", () => {
    const turns: Turn[] = turnsFrom([
      { role: "user", content: "sales?", reply: null, at: "2026-11-30T09:00:00Z" },
      { role: "assistant", content: "100", reply: { evidence: [], complete: true, data }, at: "2026-11-30T09:00:01Z" },
    ]);
    expect(turns).toEqual([
      { role: "user", content: "sales?" },
      { role: "assistant", content: "100", reply: { answer: "100", complete: true, evidence: [], data } },
    ]);
  });
  it("keeps an assistant message that has no stored figures as plain text", () => {
    expect(turnsFrom([{ role: "assistant", content: "x", reply: null, at: "" }])).toEqual([{ role: "assistant", content: "x" }]);
  });
  it("labels a conversation with its title, or the placeholder while it has none", () => {
    const s = { id: "1", title: "  ", created_at: "", updated_at: "", message_count: 0 };
    expect(sessionLabel(s, "Untitled")).toBe("Untitled");
    expect(sessionLabel({ ...s, title: "Sales last month" }, "Untitled")).toBe("Sales last month");
  });
});

describe("evidence table", () => {
  it("puts the group column first and keeps the rest in order", () => {
    expect(columnsOf([{ with_tax: 1, group: "x", before_tax: 2 }])).toEqual(["group", "with_tax", "before_tax"]);
    expect(columnsOf([])).toEqual([]);
    expect(columnsOf([{ group: "all", open_amount: -5, direction: "NEGATIVE: …", lines: 2 }])).toEqual(["group", "open_amount", "lines"]);
  });
  it("prints the query", () => {
    const t = sourceText({ model: "account.move", domain: [["state", "=", "posted"]], groupby: [], aggregates: ["amount_total_signed:sum"] });
    expect(t).toContain("account.move");
    expect(t).toContain('["state","=","posted"]');
    expect(t).toContain("group by: -");
  });
});

describe("group column values", () => {
  it("knows the API's English placeholders and the month keys, and leaves names alone", () => {
    expect(groupKind("all", undefined)).toBe("all");
    expect(groupKind("(no partner)", "partner")).toBe("nopartner");
    expect(groupKind("2026-11", "month")).toBe("month");
    expect(groupKind("2026-11", "partner")).toBe("text"); // only a month grouping reads a YYYY-MM as a month
    expect(groupKind("Gulf Builders", "partner")).toBe("text");
    expect(groupKind("all customers", "partner")).toBe("text"); // not the placeholder: shown as it is
    expect(groupKind(5, "month")).toBe("text");
  });
});

describe("period of a result", () => {
  it("reads the dates a metric was asked for, and nothing else", () => {
    expect(periodOf({ date_from: "2026-11-01", date_to: "2026-11-29" })).toEqual({ from: "2026-11-01", to: "2026-11-29" });
    expect(periodOf({ date_from: "2026-11-01" })).toEqual({ from: "2026-11-01", to: null });
    expect(periodOf({})).toBeNull();
    expect(periodOf({ date_from: "01/11/2026", date_to: 5 })).toBeNull(); // not a date: ignored, never shown
  });
});

describe("data note", () => {
  it("warns when stale, hints when unchecked, shows the time when proven", () => {
    expect(dataNote({ state: "stale", data_time: null })).toBe("stale");
    expect(dataNote({ state: "unproven", data_time: null })).toBe("unproven");
    expect(dataNote({ state: "ok", data_time: "2026-11-29T10:00:00Z" })).toBe("asOf");
    expect(dataNote({ state: "ok", data_time: null })).toBeNull();
    expect(dataNote({ state: "no_data", data_time: null })).toBeNull();
  });
});

describe("aging results", () => {
  it("knows the age buckets only when grouped by bucket", () => {
    expect(groupKind("31_60", "bucket")).toBe("bucket");
    expect(groupKind("no_due_date", "bucket")).toBe("bucket");
    expect(groupKind("31_60", "customer")).toBe("text"); // a customer happening to be called that stays a name
    expect(groupKind("something", "bucket")).toBe("text");
  });

  it("prints each bucket's own due-date filter under the base query", () => {
    const text = sourceText({
      model: "account.move",
      domain: [["state", "=", "posted"]],
      groupby: [],
      aggregates: ["amount_residual_signed:sum"],
      buckets: { not_due: [["invoice_date_due", ">=", "2026-12-14"]] },
    });
    expect(text).toContain('filter: [["state","=","posted"]]');
    expect(text).toContain('one query per bucket:\n  not_due: filter + [["invoice_date_due",">=","2026-12-14"]]');
  });

  it("prints a plain query unchanged", () => {
    expect(sourceText({ model: "m", domain: [], groupby: [], aggregates: ["x:sum"] })).toBe("m\nfilter: []\ngroup by: -\nsum: x:sum");
  });

  it("prints a document read (no grouping, no sums) with whatever else it names", () => {
    expect(sourceText({ model: "account.move", domain: [["id", "=", 12]], fields: ["name", "amount_total_signed"], order: "invoice_date desc" }))
      .toBe('account.move\nfilter: [["id","=",12]]\nfields: ["name","amount_total_signed"]\norder: invoice_date desc');
  });
});

describe("columns of the document tools", () => {
  it("hides the ids that are only there for the links and the model", () => {
    const row = { id: 12, number: "INV/1", partner: "Nour", partner_id: 3, total: 10 };
    expect(columnsOf([row], "find_invoices")).toEqual(["number", "partner", "total"]);
    expect(columnsOf([row])).toEqual(["id", "number", "partner", "partner_id", "total"]);
    expect(columnsOf([{ date: "2026-01-02", number: "INV/1", move_id: 12, balance: 5 }], "statement")).toEqual(["date", "number", "balance"]);
  });
});

describe("the spend caps", () => {
  it("reads a 429 spend refusal and ignores any other body", () => {
    expect(spendRefusal({ detail: { code: "spend_cap", cap: "office_daily", resets_at: "2026-12-14T21:00:00+00:00" } })).toEqual({
      blocked: true,
      cap: "office_daily",
      resets_at: "2026-12-14T21:00:00+00:00",
    });
    expect(spendRefusal({ detail: { code: "spend_cap", cap: "something_new" } })).toEqual({ blocked: true, cap: null, resets_at: null });
    expect(spendRefusal({ detail: "Too many requests" })).toBeNull();
    expect(spendRefusal(null)).toBeNull();
  });
  it("words today's limit or this month's, and says nothing while there is room", () => {
    expect(spendMessageKey(OPEN_SPEND)).toBeNull();
    expect(spendMessageKey({ blocked: true, cap: "office_daily", resets_at: null })).toBe("spendDaily");
    expect(spendMessageKey({ blocked: true, cap: "department_monthly", resets_at: null })).toBe("spendMonthly");
    expect(spendMessageKey({ blocked: true, cap: null, resets_at: null })).toBe("spendMonthly"); // unknown: the longer wait is the safer word
  });
  it("keeps why a stored answer stopped", () => {
    const data = { state: "ok" as const, data_time: null };
    const [turn] = turnsFrom([{ role: "assistant", content: "", reply: { evidence: [], complete: false, stopped: "spend", data }, at: "" }]);
    expect(turn.reply?.stopped).toBe("spend");
  });
});

describe("tool rows", () => {
  it("write the time as the scope does", () => {
    expect(formatSeconds(40)).toBe("< 0.1 s");
    expect(formatSeconds(420)).toBe("0.4 s");
    expect(formatSeconds(2750)).toBe("2.8 s");
    expect(formatSeconds(12400)).toBe("12 s");
  });
  it("say which Odoo model and which period a call read", () => {
    const e: Evidence = {
      metric: "sales", title: "Sales", params: { date_from: "2026-11-01", date_to: "2026-11-30", as_of: "nonsense" }, note: "", truncated: false, rows: [],
      source: { model: "account.move", domain: [], groupby: [], aggregates: [] },
    };
    expect(toolTarget(e)).toEqual({ model: "account.move", from: "2026-11-01", to: "2026-11-30", asOf: null });
    expect(toolTarget(undefined)).toBeNull();
  });
  it("come back with a stored answer, and an old answer without them stays as it was", () => {
    const data = { state: "ok" as const, data_time: null };
    const calls = [{ tool: "sales", ok: true, ms: 420, rows: 3, evidence: 0 }];
    const [t] = turnsFrom([{ role: "assistant", content: "x", reply: { evidence: [], complete: true, department: "bi", calls, data }, at: "" }]);
    expect(t.reply?.calls).toEqual(calls);
    expect(t.reply?.department).toBe("bi");
    const [old] = turnsFrom([{ role: "assistant", content: "x", reply: { evidence: [], complete: true, data }, at: "" }]);
    expect(old.reply).toEqual({ answer: "x", complete: true, evidence: [], data });
  });
});

describe("missions and reminders the chat prepared", () => {
  const data = { state: "ok" as const, data_time: null };
  const mission: ProposedAction = {
    id: 7, kind: "mission", state: "proposed", result_ref: null, expires_at: "2026-12-25T09:00:00Z",
    summary: { title: "Call Gulf Builders about the overdue invoices", department: "coll", owner: "Ahmed Saleh", owner_id: "u-1", due_at: "2026-12-20T14:00:00Z" },
  };
  const reminder: ProposedAction = { id: 8, kind: "reminder", state: "confirmed", result_ref: "R-5", expires_at: "2026-12-25T09:00:00Z", summary: { text: "Check the bank", due_at: "2026-12-19T07:00:00Z" } };

  it("come back with a stored answer, each with the state the server read for it", () => {
    const [t] = turnsFrom([{ role: "assistant", content: "Ready to confirm.", reply: { evidence: [], complete: true, actions: [mission, reminder], data }, at: "" }]);
    expect(t.reply?.actions).toEqual([mission, reminder]);
  });
  it("leave an answer stored before them as it was", () => {
    const [old] = turnsFrom([{ role: "assistant", content: "x", reply: { evidence: [], complete: true, data }, at: "" }]);
    expect(old.reply).toEqual({ answer: "x", complete: true, evidence: [], data });
    expect(old.reply && "actions" in old.reply).toBe(false);
  });
  it("keep a card's new state in the turns, and leave every other turn and card untouched", () => {
    const turns: Turn[] = [
      { role: "user", content: "make a task for Ahmed" },
      { role: "assistant", content: "a", reply: { answer: "a", complete: true, actions: [mission, reminder], evidence: [], data } },
      { role: "assistant", content: "b", reply: { answer: "b", complete: true, evidence: [], data } },
    ];
    const confirmed: ProposedAction = { ...mission, state: "confirmed", result_ref: "M-12" };
    const after = withAction(turns, confirmed);
    expect(after[1].reply?.actions).toEqual([confirmed, reminder]);
    expect(after[0]).toBe(turns[0]);
    expect(after[2]).toBe(turns[2]);
    expect(turns[1].reply?.actions?.[0].state).toBe("proposed"); // the old turns are not changed in place
    expect(withAction(turns, { ...mission, id: 99 })).toEqual(turns); // an action that is not there changes nothing
  });
});
