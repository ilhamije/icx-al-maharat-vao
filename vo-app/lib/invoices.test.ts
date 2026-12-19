import { describe, expect, it } from "vitest";
import type { Evidence } from "./chat";
import {
  amountText, balanceSide, DEFAULT_FILTERS, detailOf, failureOf, filtersFromQuery, filtersToQuery, invoiceLinkOf, invoiceOfEvidence, invoicesQuery,
  isDate, kindOf, pageCount, partnersOf, plainNote, positiveId, rowStatus, statementApiQuery, statementFromQuery, statementLinkOf, statementOfEvidence,
  statementPath, statementToQuery, STATUS_TONE, taxesText,
} from "./invoices";

const from = (q: string) => {
  const p = new URLSearchParams(q);
  return (k: string) => p.get(k);
};
const evidence = (over: Partial<Evidence>): Evidence => ({
  metric: "invoice", title: "t", params: {}, note: "", truncated: false, rows: [], source: { model: "account.move", domain: [] }, ...over,
});

describe("the list's address and the API's query", () => {
  it("keeps a plain /invoices plain, and writes only what differs from the default", () => {
    expect(filtersToQuery(DEFAULT_FILTERS)).toBe("");
    expect(filtersToQuery({ ...DEFAULT_FILTERS, kind: "supplier", q: " INV/2026 ", status: "overdue", page: 2 })).toBe("kind=supplier&q=INV%2F2026&status=overdue&page=3");
  });
  it("reads the address back to the same filters, and anything it does not know as the default", () => {
    const f = { ...DEFAULT_FILTERS, kind: "supplier" as const, q: "Nour", status: "paid" as const, order: "largest_open" as const, from: "2026-01-01", to: "2026-03-31", page: 1 };
    expect(filtersFromQuery(from(filtersToQuery(f)))).toEqual(f);
    expect(filtersFromQuery(from("kind=staff&status=lost&order=random&from=2026-13-40&to=yesterday&page=-3"))).toEqual(DEFAULT_FILTERS);
    expect(filtersFromQuery(from("page=1.5")).page).toBe(0);
  });
  it("sends every filter by its API name, leaves out the empty ones so the API's defaults apply, and pages by offset", () => {
    expect(invoicesQuery(DEFAULT_FILTERS)).toBe("kind=customer&limit=50&offset=0");
    const qs = new URLSearchParams(invoicesQuery({ ...DEFAULT_FILTERS, q: "Nour", status: "open", order: "oldest_due", from: "2026-01-01", to: "2026-06-30", page: 2 }));
    expect(Object.fromEntries(qs)).toEqual({ kind: "customer", q: "Nour", status: "open", order: "oldest_due", date_from: "2026-01-01", date_to: "2026-06-30", limit: "50", offset: "100" });
  });
  it("counts pages, at least one", () => {
    expect(pageCount(0)).toBe(1);
    expect(pageCount(50)).toBe(1);
    expect(pageCount(51)).toBe(2);
  });
  it("takes only real dates and real ids", () => {
    expect(isDate("2026-02-28")).toBe(true);
    expect(isDate("2026-2-28")).toBe(false);
    expect(isDate(20260228)).toBe(false);
    expect(positiveId("42")).toBe(42);
    for (const bad of ["0", "-1", "4.2", "12a", "", null, undefined]) expect(positiveId(bad)).toBeNull();
  });
});

describe("the status of a row", () => {
  const row = { type: "invoice" as const, open_amount: 100, days_overdue: null };
  it("is paid when nothing is open (a cent of rounding too), overdue when open past the due date, else open", () => {
    expect(rowStatus({ ...row, open_amount: 0 })).toBe("paid");
    expect(rowStatus({ ...row, open_amount: 0.004 })).toBe("paid");
    expect(rowStatus({ ...row, days_overdue: 12 })).toBe("overdue");
    expect(rowStatus({ ...row, days_overdue: 0 })).toBe("open");
    expect(rowStatus(row)).toBe("open");
    expect(rowStatus({ ...row, type: "bill", days_overdue: 3 })).toBe("overdue");
  });
  it("is credit for a credit note or a refund, whatever is left of it: it is not money owed", () => {
    expect(rowStatus({ type: "credit_note", open_amount: -500, days_overdue: 40 })).toBe("credit");
    expect(rowStatus({ type: "refund", open_amount: 0, days_overdue: null })).toBe("credit");
  });
  it("has a tone for each status, red only for overdue", () => {
    expect(STATUS_TONE).toEqual({ paid: "ok", open: "info", overdue: "bad", credit: "muted" });
  });
  it("knows whose document it is", () => {
    expect(kindOf("invoice")).toBe("customer");
    expect(kindOf("credit_note")).toBe("customer");
    expect(kindOf("bill")).toBe("supplier");
    expect(kindOf("refund")).toBe("supplier");
  });
});

describe("amounts with their sign", () => {
  const fmt = (n: number) => n.toFixed(2);
  it("keeps a credit note's minus, and shows a zero as the column asks: the number, a dash or nothing", () => {
    expect(amountText(-500, fmt)).toBe("-500.00");
    expect(amountText(1200.5, fmt)).toBe("1200.50");
    expect(amountText(0, fmt)).toBe("0.00");
    expect(amountText(0.001, fmt, "dash")).toBe("—");
    expect(amountText(0, fmt, "blank")).toBe("");
    expect(amountText(null, fmt)).toBe("");
    expect(amountText(Number.NaN, fmt)).toBe("");
  });
  it("says which way a balance goes: a customer's plus is owed to us, a supplier's plus is owed by us", () => {
    expect(balanceSide("customer", 750)).toBe("owed_to_us");
    expect(balanceSide("customer", -20)).toBe("owed_by_us");
    expect(balanceSide("supplier", 750)).toBe("owed_by_us");
    expect(balanceSide("supplier", -20)).toBe("owed_to_us");
    expect(balanceSide("customer", 0.001)).toBe("settled");
  });
});

describe("text from Odoo", () => {
  it("turns the HTML narration into plain lines, and never keeps a tag", () => {
    expect(plainNote("<p>Payment within 30 days</p><p>Bank: X &amp; Y<br/>IBAN</p>")).toBe("Payment within 30 days\nBank: X & Y\nIBAN");
    expect(plainNote('<script>alert(1)</script><b onclick="x">hi</b>')).toBe("alert(1)hi");
    expect(plainNote(null)).toBe("");
  });
  it("lists a line's taxes whichever way they come", () => {
    expect(taxesText(["VAT 15%", "Other"])).toBe("VAT 15%, Other");
    expect(taxesText("VAT 15%")).toBe("VAT 15%");
    expect(taxesText(null)).toBe("");
  });
});

describe("the statement's address", () => {
  it("round-trips the partner, the kind and the period, and keeps a name only while no partner is chosen", () => {
    const f = { partner_id: 7, kind: "supplier" as const, from: "2026-01-01", to: "2026-06-30", q: "" };
    expect(statementFromQuery(from(statementToQuery(f)))).toEqual(f);
    expect(statementToQuery({ ...f, q: "Nour" })).not.toContain("q=");
    expect(statementToQuery({ partner_id: null, kind: "customer", from: "", to: "", q: "Nour" })).toBe("q=Nour");
  });
  it("asks the API for the partner and leaves an empty period to its default", () => {
    expect(statementApiQuery({ partner_id: 7, kind: "customer", from: "", to: "", q: "" })).toBe("partner_id=7&kind=customer");
    expect(statementApiQuery({ partner_id: 7, kind: "customer", from: "2026-01-01", to: "2026-02-01", q: "" })).toBe("partner_id=7&kind=customer&date_from=2026-01-01&date_to=2026-02-01");
  });
  it("links an invoice's partner to its statement", () => {
    expect(statementPath(7, "customer")).toBe("/invoices/statement?partner_id=7");
    expect(statementPath(7, "supplier")).toBe("/invoices/statement?partner_id=7&kind=supplier");
    expect(statementPath(null, "customer")).toBe("/invoices/statement");
  });
});

describe("answers of the API", () => {
  it("names why a page could not be shown", () => {
    expect(failureOf(503)).toBe("notOn");
    expect(failureOf(409)).toBe("noData");
    expect(failureOf(404)).toBe("notFound");
    expect(failureOf(400)).toBe("bad");
    expect(failureOf(422)).toBe("bad");
    expect(failureOf(502)).toBe("failed");
    expect(failureOf(500)).toBe("failed");
  });
  it("keeps the API's own words for a refused parameter, and nothing else", () => {
    expect(detailOf({ detail: "date_from must be a date" })).toBe("date_from must be a date");
    expect(detailOf({ detail: [{ msg: "x" }] })).toBeNull();
    expect(detailOf(null)).toBeNull();
  });
  it("reads the partners as a list or wrapped, and drops an entry without an id or a name", () => {
    const one = { id: 3, name: "Nour Trading", ref: "C003", city: false };
    expect(partnersOf([one, { id: "4", name: "x" }, { id: 5 }])).toEqual([{ id: 3, name: "Nour Trading", ref: "C003", city: null }]);
    expect(partnersOf({ rows: [one] })).toHaveLength(1);
    expect(partnersOf({ detail: "x" })).toEqual([]);
  });
});

describe("the chat's document evidence", () => {
  const header = { id: 12, number: "INV/2026/00012", type: "invoice", partner: "Nour", partner_id: 3, total: 1150, open_amount: 0, days_overdue: null };
  it("reads the invoice tool's header and payments beside its lines, and nothing from another tool", () => {
    const e = evidence({ header, payments: [{ number: "PBNK1/2026/0003", amount: 1150 }], rows: [{ description: "Rice 5 kg", amount: 1000 }] });
    const inv = invoiceOfEvidence(e);
    expect(inv?.header.number).toBe("INV/2026/00012");
    expect(inv?.lines).toHaveLength(1);
    expect(inv?.payments).toHaveLength(1);
    expect(invoiceOfEvidence({ ...e, metric: "sales" })).toBeNull();
    expect(invoiceOfEvidence(evidence({}))).toBeNull(); // an answer stored without its header: the lines show as a plain table
  });
  it("opens the invoice by its id, else the list searched for the number the tool was asked for", () => {
    expect(invoiceLinkOf(evidence({ header }))).toBe("/invoices/12");
    expect(invoiceLinkOf(evidence({ params: { number: "INV/7" } }))).toBe("/invoices?q=INV%2F7");
    expect(invoiceLinkOf(evidence({ header: { ...header, id: undefined, type: "bill", number: "BILL/9" } }))).toBe("/invoices?kind=supplier&q=BILL%2F9");
  });
  it("reads the statement tool's partner and four totals, and links to that partner's statement for the same period", () => {
    const e = evidence({
      metric: "statement", params: { partner: "nour", kind: "customer", date_from: "2026-01-01", date_to: "2026-12-18" },
      partner: { id: 3, name: "Nour Trading", ref: "C003" }, opening: 100, closing: 250, debit: 400, credit: 250,
    });
    expect(statementOfEvidence(e)).toEqual({ partner: { id: 3, name: "Nour Trading", ref: "C003" }, kind: "customer", opening: 100, closing: 250, debit: 400, credit: 250 });
    expect(statementLinkOf(e)).toBe("/invoices/statement?partner_id=3&from=2026-01-01&to=2026-12-18");
  });
  it("links to the side and the period the tool answered for (the API fills in the default period) before what the model asked", () => {
    const e = evidence({
      metric: "statement", params: { partner: "nour" }, kind: "supplier", date_from: "2026-01-01", date_to: "2026-12-18",
      partner: { id: 3, name: "Nour Trading", ref: null }, opening: 0, closing: -40, debit: 0, credit: 40,
    });
    expect(statementOfEvidence(e)?.kind).toBe("supplier");
    expect(statementLinkOf(e)).toBe("/invoices/statement?partner_id=3&kind=supplier&from=2026-01-01&to=2026-12-18");
  });
  it("without the totals there is no summary, and the link opens the picker with the name asked for", () => {
    const e = evidence({ metric: "statement", params: { partner: "Nour", kind: "supplier" } });
    expect(statementOfEvidence(e)).toBeNull();
    expect(statementLinkOf(e)).toBe("/invoices/statement?kind=supplier&q=Nour");
  });
});
