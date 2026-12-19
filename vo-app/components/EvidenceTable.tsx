"use client";

import Link from "next/link";
import { InvoiceEvidenceCard, StatementEvidenceCard } from "@/components/DocumentEvidence";
import { useDocWords } from "@/components/InvoiceBits";
import { columnsOf, groupKind, periodOf, sourceText, type Evidence } from "@/lib/chat";
import { formatAmount, formatDate, formatMonth } from "@/lib/format";
import { fill } from "@/lib/findings";
import { useI18n } from "@/lib/i18n/provider";
import { isDate } from "@/lib/invoices";

// Columns of the document tools (2026-12-18): counts shown as whole numbers, not as money; dates written as everywhere else.
const PLAIN_NUMBERS = ["documents", "lines", "payments", "days_overdue", "quantity", "discount"];
const DATE_COLUMNS = ["invoice_date", "due_date", "date"];

// The figures behind an answer or a card: the rows and the exact query. Shared by Ask the Accountant and the finance summary,
// because both use the same metrics and must show the same evidence.
export function EvidenceTable({ e }: { e: Evidence }) {
  const { t, lang } = useI18n();
  const docWords = useDocWords();
  const cols = columnsOf(e.rows, e.metric);
  const p = periodOf(e.params);
  const day = (d: string | null) => (d ? formatDate(`${d}T12:00:00Z`, lang) : "…");
  const words = (t.ask.metrics as Record<string, { title: string; note: string }>)[e.metric]; // the API names are English: translate by metric id
  // "by month", "by customer" (sales, receivables, collections), "by supplier" (purchases, payables); aging is "by age" unless grouped by partner
  const aging = e.metric.endsWith("_aging");
  const supplierSide = e.metric === "purchases" || e.metric === "payables" || e.metric === "payables_aging";
  const by = e.params.group_by === "partner" ? (supplierSide ? "supplier" : "customer") : aging ? "bucket" : e.params.group_by;
  const asOf = typeof e.params.as_of === "string" && /^\d{4}-\d{2}-\d{2}$/.test(e.params.as_of) ? e.params.as_of : null;
  const grouped = typeof by === "string" ? (t.ask.groupBy as Record<string, string>)[by] : undefined;
  // the first column is named for what it groups by: Month, Customer, Supplier (else the generic "Group")
  const groupName = typeof by === "string" ? (t.ask.groupColumn as Record<string, string>)[by] : undefined;
  const label = (c: string) => (c === "group" && groupName) || (t.ask.columns as Record<string, string>)[c] || c;
  // the document's number opens it: find_invoices names its id, a statement line its entry's (a payment's entry has no invoice page and says so)
  const docId = (r: Record<string, unknown>) => (e.metric === "find_invoices" ? r.id : e.metric === "statement" ? r.move_id : null);
  const cell = (c: string, v: string | number, r: Record<string, unknown>) => {
    if (v === null || v === undefined) return "";
    if (typeof v === "number") return PLAIN_NUMBERS.includes(c) ? v : formatAmount(v, lang);
    if (Array.isArray(v)) return (v as unknown[]).join(", ");
    if (c === "number") {
      const id = docId(r);
      return typeof id === "number" ? <Link className="link" href={`/invoices/${id}`}><bdi dir="ltr">{v}</bdi></Link> : v;
    }
    if (DATE_COLUMNS.includes(c) && isDate(v)) return day(v);
    if (c === "type") return docWords.type(v);
    if (c === "payment_state") return docWords.paymentState(v);
    if (c !== "group") return v;
    const kind = groupKind(v, typeof by === "string" ? by : undefined);
    if (kind === "bucket") return (t.ask.buckets as Record<string, string>)[v] ?? v;
    return kind === "all" ? t.ask.all : kind === "nopartner" ? t.ask.noPartner : kind === "month" ? formatMonth(v, lang) : v;
  };
  return (
    <>
      {e.metric === "invoice" && <InvoiceEvidenceCard e={e} />}
      {e.metric === "statement" && <StatementEvidenceCard e={e} />}
      <details className="card" style={{ marginBlockStart: ".5rem" }}>
        <summary dir="auto">
          {words?.title ?? e.title}
          {grouped && <span className="muted"> · {grouped}</span>}
          {typeof e.total === "number" && <span className="muted"> · {fill(t.invoices.showing, { shown: e.rows.length, total: e.total })}</span>}
          {p && <span className="muted"> · <span dir="ltr">{day(p.from)} – {day(p.to)}</span></span>}
          {asOf && <span className="muted"> · {fill(t.ask.asOf, { date: day(asOf) })}</span>}
        </summary>
        <p className="muted" dir="auto">{words?.note ?? e.note}</p>
        {e.rows.length === 0 ? (
          <p className="muted">{t.ask.empty}</p>
        ) : (
          <div style={{ overflowX: "auto" }}>
            <table>
              <thead>
                <tr>{cols.map((c) => <th key={c} scope="col">{label(c)}</th>)}</tr>
              </thead>
              <tbody>
                {e.rows.map((r, i) => (
                  <tr key={i}>
                    {cols.map((c) => (
                      // a name keeps the page's alignment (an Arabic name in an English page is not pushed to the other side); numbers read left to right
                      <td key={c} dir={typeof r[c] === "number" ? "ltr" : undefined} style={typeof r[c] === "number" ? { textAlign: "end" } : undefined}>
                        {cell(c, r[c], r)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {e.truncated && <p className="muted">{t.ask.truncated}</p>}
        <p className="muted" style={{ marginBlockEnd: ".2rem" }}>{t.ask.source}</p>
        <pre dir="ltr" className="source-text">{sourceText(e.source)}</pre>
      </details>
    </>
  );
}
