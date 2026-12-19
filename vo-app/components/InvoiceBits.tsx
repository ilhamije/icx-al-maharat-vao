"use client";

import Link from "next/link";
import { formatAmount, formatDate } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { rowStatus, STATUS_TONE, type Failure, type InvoiceRow } from "@/lib/invoices";

// Small pieces shared by the invoice list, one invoice, the statement and the chat's document evidence (plans/invoices-design.md, 2026-12-18).

// The two tabs over the list and the statement. Links, not buttons: each tab is its own address, so the back button and a shared link work.
export function InvoiceTabs({ active }: { active: "list" | "statement" }) {
  const { t } = useI18n();
  const w = t.invoices.tabs;
  return (
    <nav className="iv-tabs" aria-label={w.label}>
      <Link href="/invoices" aria-current={active === "list" ? "page" : undefined}>{w.list}</Link>
      <Link href="/invoices/statement" aria-current={active === "statement" ? "page" : undefined}>{w.statement}</Link>
    </nav>
  );
}

// The pill of a document: paid, open, overdue or credit, in the tones the other screens use.
export function StatusPill({ row }: { row: Pick<InvoiceRow, "type" | "open_amount" | "days_overdue"> }) {
  const { t } = useI18n();
  const s = rowStatus(row);
  return <span className={`pill ct-tone-${STATUS_TONE[s]}`}>{t.invoices.status[s]}</span>;
}

// The words of a document type (invoice, credit note, bill, refund) and of Odoo's payment state; an unknown value is shown as it came.
export function useDocWords() {
  const { t } = useI18n();
  const w = t.invoices;
  return {
    type: (v: unknown) => (typeof v === "string" ? (w.types as Record<string, string>)[v] ?? (w.lineTypes as Record<string, string>)[v] ?? v : ""),
    paymentState: (v: unknown) => (typeof v === "string" ? (w.paymentStates as Record<string, string>)[v] ?? v : ""),
  };
}

// Dates arrive as YYYY-MM-DD: read at noon UTC, so no time zone moves them to the day before.
export function useDay() {
  const { lang } = useI18n();
  return (d: string | null | undefined) => (d ? formatDate(`${d}T12:00:00Z`, lang) : "");
}

export function useAmount() {
  const { lang } = useI18n();
  return (n: number) => formatAmount(n, lang);
}

// Why a page has nothing to show, in the page's words; a refused parameter also shows the API's own sentence (English, from the server).
export function FailureNote({ failure, detail, notFound }: { failure: Failure; detail?: string | null; notFound?: string }) {
  const { t } = useI18n();
  const w = t.invoices;
  if (failure === "notFound") return <p className="muted" role="status">{notFound ?? w.failed}</p>;
  if (failure === "bad") {
    return (
      <div role="alert">
        <p className="error">{w.bad}</p>
        {detail && <p className="muted small" dir="ltr">{detail}</p>}
      </div>
    );
  }
  return <p className={failure === "failed" ? "error" : "muted"} role={failure === "failed" ? "alert" : "status"}>{w[failure]}</p>;
}
