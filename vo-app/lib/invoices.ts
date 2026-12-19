// Single invoices and statements (plans/invoices-design.md, 2026-12-18), as GET /invoices, /invoices/{id}, /partners and /statements send them
// (vo-api app/documents.py, app/routers/invoices.py). Read by code from the copy of Odoo: nothing is written anywhere and no AI model is used.
// The chat's find_invoices, invoice and statement tools return the same shapes, so its evidence is read with the same helpers.
import { apiFetch } from "./api";
import type { Evidence, Source } from "./chat";

// Customer documents (invoices and credit notes) or supplier documents (vendor bills and refunds): the API's `kind`.
export const KINDS = ["customer", "supplier"] as const;
export type Kind = (typeof KINDS)[number];
export type DocType = "invoice" | "credit_note" | "bill" | "refund";

// The status chips, as the API's `status` filter names them.
export const STATUSES = ["all", "open", "overdue", "paid"] as const;
export type StatusFilter = (typeof STATUSES)[number];
// The API's `order`: newest first (its default), oldest due date first, largest open amount, largest total.
export const ORDERS = ["newest", "oldest_due", "largest_open", "largest_total"] as const;
export type Order = (typeof ORDERS)[number];

// One document of the list. Amounts are in the company currency with their natural sign: an invoice or a bill is positive, a credit note
// or a refund negative. `days_overdue` is null when the document is not past its due date (or has none), and always for a credit note or a
// refund (the API never calls one overdue since 2026-12-18, the same rule as rowStatus below).
export type InvoiceRow = {
  id: number;
  number: string;
  type: DocType;
  partner: string | null;
  partner_id: number | null;
  invoice_date: string | null;
  due_date: string | null;
  days_overdue: number | null;
  total: number;
  open_amount: number;
  payment_state: string | null;
  ref: string | null;
};
export type InvoiceList = { rows: InvoiceRow[]; total: number; limit: number; offset: number; note: string };
// `currency`: the document's own currency, sent only when it is not the company's, with `currency_total`, its total in that currency; every
// other amount stays in the company's.
export type InvoiceHeader = InvoiceRow & {
  untaxed: number;
  tax: number;
  currency: string | null;
  currency_total?: number | null;
  journal: string | null;
  narration: string | null;
};
// `type` is Odoo's display_type: product, line_section or line_note. `amount` is before tax, in the company currency.
export type InvoiceLine = {
  description: string;
  type: string;
  quantity: number | null;
  unit_price: number | null;
  discount: number | null;
  amount: number | null;
  taxes: string | string[] | null;
};
export type PaymentKind = "payment" | "credit_note" | "entry";
export type InvoicePayment = { date: string | null; number: string; kind: PaymentKind; amount: number; journal: string | null };
export type Invoice = { header: InvoiceHeader; lines: InvoiceLine[]; payments: InvoicePayment[]; note: string; source: Source };
export type Partner = { id: number; name: string; ref: string | null; city: string | null };
export type StatementRow = { date: string; number: string; move_id: number | null; description: string; debit: number; credit: number; balance: number };
export type Statement = {
  partner: { id: number; name: string; ref: string | null };
  kind: Kind;
  date_from: string;
  date_to: string;
  opening: number;
  closing: number;
  debit: number;
  credit: number;
  rows: StatementRow[];
  truncated: boolean;
  note: string;
  source: Source;
};

export const PAGE_SIZE = 50; // the API's default page; its most is 100

// ---- the list's filters: they live in the address bar, so the back button from an invoice returns to the same list ----

export type InvoiceFilters = { kind: Kind; q: string; status: StatusFilter; order: Order; from: string; to: string; page: number };
export const DEFAULT_FILTERS: InvoiceFilters = { kind: "customer", q: "", status: "all", order: "newest", from: "", to: "", page: 0 };

const DATE = /^\d{4}-\d{2}-\d{2}$/;
export function isDate(v: unknown): v is string {
  return typeof v === "string" && DATE.test(v) && !Number.isNaN(Date.parse(`${v}T00:00:00Z`));
}
const oneOf = <T extends string>(list: readonly T[], v: string | null, fallback: T): T => (list as readonly string[]).includes(v ?? "") ? (v as T) : fallback;

export function filtersFromQuery(get: (k: string) => string | null): InvoiceFilters {
  const page = Number(get("page"));
  return {
    kind: oneOf(KINDS, get("kind"), "customer"),
    q: (get("q") ?? "").slice(0, 100),
    status: oneOf(STATUSES, get("status"), "all"),
    order: oneOf(ORDERS, get("order"), "newest"),
    from: isDate(get("from")) ? (get("from") as string) : "",
    to: isDate(get("to")) ? (get("to") as string) : "",
    // the address shows page 1 for the first page; anything that is not a whole number above 1 is the first page
    page: Number.isInteger(page) && page > 1 ? page - 1 : 0,
  };
}

// The address bar: only what differs from the default, so a plain /invoices stays plain.
export function filtersToQuery(f: InvoiceFilters): string {
  const qs = new URLSearchParams();
  if (f.kind !== "customer") qs.set("kind", f.kind);
  if (f.q.trim()) qs.set("q", f.q.trim());
  if (f.status !== "all") qs.set("status", f.status);
  if (f.order !== "newest") qs.set("order", f.order);
  if (f.from) qs.set("from", f.from);
  if (f.to) qs.set("to", f.to);
  if (f.page > 0) qs.set("page", String(f.page + 1));
  return qs.toString();
}

// The API's query (GET /invoices): every parameter by its API name; an empty one is left out so the API's default applies.
export function invoicesQuery(f: InvoiceFilters, size: number = PAGE_SIZE): string {
  const qs = new URLSearchParams({ kind: f.kind });
  if (f.q.trim()) qs.set("q", f.q.trim());
  if (f.status !== "all") qs.set("status", f.status);
  if (f.order !== "newest") qs.set("order", f.order);
  if (f.from) qs.set("date_from", f.from);
  if (f.to) qs.set("date_to", f.to);
  qs.set("limit", String(size));
  qs.set("offset", String(Math.max(0, f.page) * size));
  return qs.toString();
}

export function pageCount(total: number, size: number = PAGE_SIZE): number {
  return Math.max(1, Math.ceil(total / size));
}

// ---- one row ----

// What the pill of a document says. A credit note or a refund is "credit" whatever is left of it (decided 2026-12-18: it is not money owed,
// so "overdue" or "open" would mislead). Otherwise nothing open is paid, open past the due date is overdue, the rest is open. A cent of
// rounding left over is paid.
export type RowStatus = "paid" | "open" | "overdue" | "credit";
export function rowStatus(r: Pick<InvoiceRow, "type" | "open_amount" | "days_overdue">): RowStatus {
  if (r.type === "credit_note" || r.type === "refund") return "credit";
  if (Math.abs(r.open_amount ?? 0) < 0.005) return "paid";
  return (r.days_overdue ?? 0) > 0 ? "overdue" : "open";
}
// The tones the other screens use (office.css ct-tone-*): green paid, blue open, red overdue, grey credit.
export const STATUS_TONE: Record<RowStatus, "ok" | "info" | "bad" | "muted"> = { paid: "ok", open: "info", overdue: "bad", credit: "muted" };

// Whose document it is: invoices and credit notes are a customer's, bills and refunds a supplier's.
export function kindOf(type: DocType | string): Kind {
  return type === "bill" || type === "refund" ? "supplier" : "customer";
}

// An amount as a table shows it, with its sign: a credit note's -500.00 stays negative (the design's natural sign). `zero` says what a zero
// shows: the number, a dash (an open amount that is paid) or nothing (the empty side of a debit and credit pair).
export function amountText(v: number | null | undefined, format: (n: number) => string, zero: "number" | "dash" | "blank" = "number"): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "";
  if (Math.abs(v) < 0.005) return zero === "dash" ? "—" : zero === "blank" ? "" : format(0);
  return format(v);
}

// Which way a statement balance goes. A customer's balance is debit - credit (positive: they owe us); a supplier's is credit - debit
// (positive: we owe them). The amount keeps its sign; these words say what the sign means.
export type BalanceSide = "owed_to_us" | "owed_by_us" | "settled";
export function balanceSide(kind: Kind, balance: number): BalanceSide {
  if (!Number.isFinite(balance) || Math.abs(balance) < 0.005) return "settled";
  const positive = balance > 0;
  return kind === "customer" ? (positive ? "owed_to_us" : "owed_by_us") : positive ? "owed_by_us" : "owed_to_us";
}

// Odoo's narration is an HTML field: shown as plain text (React escapes it), paragraphs and line breaks kept as new lines.
export function plainNote(html: string | null | undefined): string {
  if (!html) return "";
  const text = html
    .replace(/<br\s*\/?>/gi, "\n")
    .replace(/<\/(p|div|li|h[1-6])>/gi, "\n")
    .replace(/<[^>]*>/g, "")
    .replace(/&nbsp;/g, " ")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/&amp;/g, "&");
  return text.replace(/\n{3,}/g, "\n\n").trim();
}

// A line's taxes, whichever way the API lists them.
export function taxesText(t: InvoiceLine["taxes"]): string {
  if (Array.isArray(t)) return t.filter((x) => typeof x === "string" && x).join(", ");
  return typeof t === "string" ? t : "";
}

// ---- the statement's address ----

export type StatementFilters = { partner_id: number | null; kind: Kind; from: string; to: string; q: string };
export function statementFromQuery(get: (k: string) => string | null): StatementFilters {
  return {
    partner_id: positiveId(get("partner_id")),
    kind: oneOf(KINDS, get("kind"), "customer"),
    from: isDate(get("from")) ? (get("from") as string) : "",
    to: isDate(get("to")) ? (get("to") as string) : "",
    q: (get("q") ?? "").slice(0, 100), // a name to start the picker with (the chat's link when it had no partner id)
  };
}
export function statementToQuery(f: StatementFilters): string {
  const qs = new URLSearchParams();
  if (f.partner_id) qs.set("partner_id", String(f.partner_id));
  if (f.kind !== "customer") qs.set("kind", f.kind);
  if (f.from) qs.set("from", f.from);
  if (f.to) qs.set("to", f.to);
  if (!f.partner_id && f.q.trim()) qs.set("q", f.q.trim());
  return qs.toString();
}
// GET /statements: an empty period is left out, so the API's default applies (1 January of this year to today).
export function statementApiQuery(f: StatementFilters): string {
  const qs = new URLSearchParams({ partner_id: String(f.partner_id ?? ""), kind: f.kind });
  if (f.from) qs.set("date_from", f.from);
  if (f.to) qs.set("date_to", f.to);
  return qs.toString();
}
export function statementPath(partnerId: number | null | undefined, kind: Kind): string {
  const qs = statementToQuery({ partner_id: partnerId ?? null, kind, from: "", to: "", q: "" });
  return qs ? `/invoices/statement?${qs}` : "/invoices/statement";
}

// An id from the address: a whole number above 0, else null.
export function positiveId(raw: string | null | undefined): number | null {
  if (!raw || !/^\d{1,12}$/.test(raw)) return null;
  const n = Number(raw);
  return n > 0 ? n : null;
}

// ---- reading ----

// Why a page could not be shown, from the status of the answer: the mirror is not configured (503), no data was copied yet (409), no such
// document (404), a parameter the API refused (400 and 422, with its message), anything else (the mirror failed: try again).
export type Failure = "notOn" | "noData" | "notFound" | "bad" | "failed";
export function failureOf(status: number): Failure {
  if (status === 503) return "notOn";
  if (status === 409) return "noData";
  if (status === 404) return "notFound";
  if (status === 400 || status === 422) return "bad";
  return "failed";
}
export type Loaded<T> = { ok: true; data: T } | { ok: false; failure: Failure; detail: string | null };

// The API's own words for a refused parameter (FastAPI's {"detail": "..."}), or null.
export function detailOf(body: unknown): string | null {
  const d = (body as { detail?: unknown } | null)?.detail;
  return typeof d === "string" && d.trim() ? d.trim() : null;
}

async function getJson<T>(path: string): Promise<Loaded<T>> {
  try {
    const res = await apiFetch(path);
    if (!res.ok) {
      let detail: string | null = null;
      try {
        detail = detailOf(await res.json());
      } catch {
        detail = null;
      }
      return { ok: false, failure: failureOf(res.status), detail };
    }
    return { ok: true, data: (await res.json()) as T };
  } catch {
    return { ok: false, failure: "failed", detail: null };
  }
}

export const fetchInvoices = (f: InvoiceFilters) => getJson<InvoiceList>(`/invoices?${invoicesQuery(f)}`);
export const fetchInvoice = (id: number) => getJson<Invoice>(`/invoices/${id}`);
export const fetchStatement = (f: StatementFilters) => getJson<Statement>(`/statements?${statementApiQuery(f)}`);
export async function fetchPartners(q: string, kind: Kind): Promise<Loaded<Partner[]>> {
  const r = await getJson<unknown>(`/partners?${new URLSearchParams({ q: q.trim(), kind })}`);
  return r.ok ? { ok: true, data: partnersOf(r.data) } : r;
}

// GET /partners sends a list; a list wrapped in an object ({"rows": [...]}) is read too, and an entry without an id or a name is left out.
export function partnersOf(body: unknown): Partner[] {
  const list = Array.isArray(body) ? body : (body as { rows?: unknown; partners?: unknown } | null)?.rows ?? (body as { partners?: unknown } | null)?.partners;
  if (!Array.isArray(list)) return [];
  return list
    .filter((p): p is Record<string, unknown> => typeof p === "object" && p !== null && typeof p.id === "number" && typeof p.name === "string")
    .map((p) => ({ id: p.id as number, name: p.name as string, ref: typeof p.ref === "string" && p.ref ? p.ref : null, city: typeof p.city === "string" && p.city ? p.city : null }));
}

// ---- the chat's evidence (the find_invoices, invoice and statement tools) ----

// The invoice tool's result: the header and the payments beside the lines (in `rows`). Null when the evidence does not carry a header
// (an answer stored before the tool existed, or an API that left it out): the screen then shows the lines as a plain table.
export function invoiceOfEvidence(e: Evidence): { header: InvoiceHeader; lines: InvoiceLine[]; payments: InvoicePayment[] } | null {
  if (e.metric !== "invoice") return null;
  const h = e.header as Partial<InvoiceHeader> | undefined;
  if (!h || typeof h !== "object" || typeof h.number !== "string") return null;
  return {
    header: h as InvoiceHeader,
    lines: e.rows as unknown as InvoiceLine[],
    payments: Array.isArray(e.payments) ? (e.payments as InvoicePayment[]) : [],
  };
}

// The statement tool's result: the partner and the four totals beside the lines (in `rows`). Null when they are missing.
export type StatementSummary = { partner: { id: number | null; name: string; ref: string | null }; kind: Kind; opening: number; closing: number; debit: number; credit: number };
// The side and the period the tool answered for: its own (the API fills in the default period) before what the model asked.
function answered(e: Evidence): { kind: Kind; from: string; to: string } {
  const pick = (own: unknown, asked: unknown) => (isDate(own) ? own : isDate(asked) ? asked : "");
  const kind = typeof e.kind === "string" ? e.kind : typeof e.params.kind === "string" ? e.params.kind : null;
  return { kind: oneOf(KINDS, kind, "customer"), from: pick(e.date_from, e.params.date_from), to: pick(e.date_to, e.params.date_to) };
}
export function statementOfEvidence(e: Evidence): StatementSummary | null {
  if (e.metric !== "statement") return null;
  const p = e.partner as { id?: unknown; name?: unknown; ref?: unknown } | undefined;
  const nums = [e.opening, e.closing, e.debit, e.credit];
  if (!p || typeof p.name !== "string" || !nums.every((n) => typeof n === "number")) return null;
  const { kind } = answered(e);
  return {
    partner: { id: typeof p.id === "number" ? p.id : null, name: p.name, ref: typeof p.ref === "string" && p.ref ? p.ref : null },
    kind,
    opening: e.opening as number,
    closing: e.closing as number,
    debit: e.debit as number,
    credit: e.credit as number,
  };
}

// Where the statement link of a chat answer goes: the partner's own statement when the tool named its id, else the statement page with the
// name in the picker.
export function statementLinkOf(e: Evidence): string {
  const s = statementOfEvidence(e);
  const { kind, from, to } = answered(e);
  const q = s?.partner.name ?? (typeof e.params.partner === "string" ? e.params.partner : "");
  const qs = statementToQuery({ partner_id: s?.partner.id ?? null, kind, from, to, q });
  return qs ? `/invoices/statement?${qs}` : "/invoices/statement";
}

// Where "Open invoice" goes: the invoice by its id, else the list searched for its number.
export function invoiceLinkOf(e: Evidence): string {
  const inv = invoiceOfEvidence(e);
  if (inv && typeof inv.header.id === "number") return `/invoices/${inv.header.id}`;
  const number = inv?.header.number ?? (typeof e.params.number === "string" ? e.params.number : "");
  const qs = filtersToQuery({ ...DEFAULT_FILTERS, kind: inv ? kindOf(inv.header.type) : "customer", q: number });
  return qs ? `/invoices?${qs}` : "/invoices";
}
