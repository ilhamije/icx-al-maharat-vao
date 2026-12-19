"use client";

import Link from "next/link";
import { StatusPill, useAmount, useDay, useDocWords } from "@/components/InvoiceBits";
import type { Evidence } from "@/lib/chat";
import { useI18n } from "@/lib/i18n/provider";
import { amountText, balanceSide, invoiceLinkOf, invoiceOfEvidence, statementLinkOf, statementOfEvidence } from "@/lib/invoices";

// The chat's document answers (plans/invoices-design.md, 2026-12-18), shown above the evidence table that keeps the rows and the query: the
// invoice tool as a compact invoice card with the way to its page, the statement tool as its opening and closing with the way to the statement.
// An answer without the header or the totals (stored before these tools, or an API that left them out) shows only the link.

export function InvoiceEvidenceCard({ e }: { e: Evidence }) {
  const { t } = useI18n();
  const w = t.invoices;
  const d = w.detail;
  const day = useDay();
  const amount = useAmount();
  const words = useDocWords();
  const inv = invoiceOfEvidence(e);
  const link = invoiceLinkOf(e);
  if (!inv) return <p className="iv-chat-link"><Link className="link" href={link}>{w.chat.open}</Link></p>;
  const h = inv.header;
  return (
    <div className="card iv-chat-card">
      <div className="iv-chat-top">
        <b><bdi dir="ltr">{h.number}</bdi></b>
        <StatusPill row={h} />
      </div>
      <p className="muted small iv-chat-sub">
        {words.type(h.type)}
        {h.partner && <> · <bdi>{h.partner}</bdi></>}
      </p>
      <dl className="iv-chat-figs">
        <div><dt>{d.date}</dt><dd><span dir="ltr">{day(h.invoice_date) || "—"}</span></dd></div>
        <div><dt>{d.due}</dt><dd><span dir="ltr">{day(h.due_date) || "—"}</span></dd></div>
        <div><dt>{d.total}</dt><dd><span className="num">{amountText(h.total, amount)}</span></dd></div>
        <div><dt>{d.open}</dt><dd><span className="num">{amountText(h.open_amount, amount, "dash")}</span></dd></div>
      </dl>
      {inv.payments.length > 0 && (
        <ul className="iv-chat-pays" aria-label={d.payments}>
          {inv.payments.map((p, i) => (
            <li key={i}>
              <bdi dir="ltr">{p.number}</bdi>
              <span className="muted"><span dir="ltr">{day(p.date)}</span> · {(d.payKinds as Record<string, string>)[p.kind] ?? p.kind}</span>
              <span className="num">{amountText(p.amount, amount)}</span>
            </li>
          ))}
        </ul>
      )}
      <Link className="btn btn-quiet" href={link}>{w.chat.open}</Link>
    </div>
  );
}

export function StatementEvidenceCard({ e }: { e: Evidence }) {
  const { t } = useI18n();
  const w = t.invoices;
  const s = w.statement;
  const amount = useAmount();
  const st = statementOfEvidence(e);
  const link = statementLinkOf(e);
  if (!st) return <p className="iv-chat-link"><Link className="link" href={link}>{w.chat.openStatement}</Link></p>;
  const fig = (label: string, v: number, words: boolean) => (
    <div>
      <dt>{label}</dt>
      <dd><span className="num">{amountText(v, amount)}</span>{words && <small className="muted"> {s.side[balanceSide(st.kind, v)]}</small>}</dd>
    </div>
  );
  return (
    <div className="card iv-chat-card">
      <div className="iv-chat-top">
        <b><bdi>{st.partner.name}</bdi></b>
        <span className="muted small">{w.kind[st.kind]}</span>
      </div>
      <dl className="iv-chat-figs">
        {fig(s.opening, st.opening, true)}
        {fig(s.closing, st.closing, true)}
        {fig(s.periodDebit, st.debit, false)}
        {fig(s.periodCredit, st.credit, false)}
      </dl>
      <Link className="btn btn-quiet" href={link}>{w.chat.openStatement}</Link>
    </div>
  );
}
