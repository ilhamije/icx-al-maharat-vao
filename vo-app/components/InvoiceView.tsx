"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { FailureNote, StatusPill, useAmount, useDay, useDocWords } from "@/components/InvoiceBits";
import { sourceText } from "@/lib/chat";
import { fill } from "@/lib/findings";
import { DEFAULT_CURRENCY, formatMoney } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import {
  amountText, fetchInvoice, filtersToQuery, DEFAULT_FILTERS, kindOf, plainNote, rowStatus, statementPath, taxesText,
  type Failure, type Invoice,
} from "@/lib/invoices";
import { countText } from "@/lib/plural";

// One invoice or bill (plans/invoices-design.md, 2026-12-18): its header with the status, the totals, the lines, what was paid or credited
// against it, and the way to the partner's statement. Read by code from the copy of Odoo; a draft, a cancelled document, a payment or a journal
// entry has no page here (404 from the API).
export function InvoiceView({ id }: { id: number | null }) {
  const { t, lang } = useI18n();
  const w = t.invoices;
  const d = w.detail;
  const [data, setData] = useState<Invoice | null>(null);
  const [failure, setFailure] = useState<{ failure: Failure; detail: string | null } | null>(null);
  const day = useDay();
  const amount = useAmount();
  const words = useDocWords();

  useEffect(() => {
    if (id === null) {
      setFailure({ failure: "notFound", detail: null });
      return;
    }
    let live = true;
    setData(null);
    setFailure(null);
    fetchInvoice(id).then((r) => {
      if (!live) return;
      if (r.ok) setData(r.data);
      else setFailure({ failure: r.failure, detail: r.detail });
    });
    return () => {
      live = false;
    };
  }, [id]);

  const kind = data ? kindOf(data.header.type) : "customer";
  const backQs = filtersToQuery({ ...DEFAULT_FILTERS, kind });
  const back = <Link className="link iv-back" href={backQs ? `/invoices?${backQs}` : "/invoices"}>{d.back}</Link>;

  if (!data) {
    return (
      <div className="ib iv">
        {back}
        {failure ? <FailureNote failure={failure.failure} detail={failure.detail} notFound={d.notFound} /> : <p className="muted" role="status">{d.loading}</p>}
      </div>
    );
  }

  const h = data.header;
  const money = (v: number) => formatMoney(v, null, lang);
  const status = rowStatus(h);
  const note = plainNote(h.narration);
  const otherCurrency = h.currency && h.currency !== DEFAULT_CURRENCY ? h.currency : null;
  const figure = (label: string, v: number, tone?: string) => (
    <div className={`card of-kcard iv-k${tone ? ` ct-tone-${tone}` : ""}`}>
      <span className="of-k-label">{label}</span>
      {/* the figure is a left-to-right island inside a line that keeps the page's direction, so it sits at the card's start in Arabic too */}
      <span className="iv-k-fig" title={money(v)}><span className="num">{amountText(v, amount)}</span><small>{DEFAULT_CURRENCY}</small></span>
    </div>
  );

  return (
    <div className="ib iv">
      {back}
      <header className="ib-head">
        <div className="ib-head-text">
          <h1 className="ib-title"><bdi dir="ltr">{h.number}</bdi> <StatusPill row={h} /></h1>
          <p className="ib-sub">
            {words.type(h.type)}
            {h.partner && <> · <bdi>{h.partner}</bdi></>}
            {h.payment_state && <> · {words.paymentState(h.payment_state)}</>}
          </p>
        </div>
        {h.partner_id ? (
          <Link className="btn btn-quiet" href={statementPath(h.partner_id, kind)}>{kind === "supplier" ? d.statementSupplier : d.statementCustomer}</Link>
        ) : null}
      </header>

      <div className="iv-grid">
        <section className="card ib-card" aria-labelledby="iv-head">
          <h2 id="iv-head" className="sr-only">{h.number}</h2>
          <dl className="iv-facts">
            <div><dt>{kind === "supplier" ? d.supplier : d.customer}</dt><dd><bdi>{h.partner ?? "—"}</bdi></dd></div>
            <div><dt>{d.date}</dt><dd><span dir="ltr">{day(h.invoice_date) || "—"}</span></dd></div>
            <div>
              <dt>{d.due}</dt>
              <dd>
                <span dir="ltr">{day(h.due_date) || "—"}</span>
                {status === "overdue" && <> <span className="iv-late">{countText(w.daysOverdue, h.days_overdue ?? 0, lang)}</span></>}
              </dd>
            </div>
            {h.ref && <div><dt>{d.ref}</dt><dd><bdi>{h.ref}</bdi></dd></div>}
            {h.journal && <div><dt>{d.journal}</dt><dd><bdi>{h.journal}</bdi></dd></div>}
          </dl>
          {otherCurrency && (
            <p className="ib-note">
              {typeof h.currency_total === "number"
                ? fill(d.otherCurrencyTotal, { currency: otherCurrency, total: `\u2066${formatMoney(h.currency_total, otherCurrency, lang)}\u2069`, company: DEFAULT_CURRENCY })
                : fill(d.otherCurrency, { currency: otherCurrency, company: DEFAULT_CURRENCY })}
            </p>
          )}
        </section>

        <div className="iv-figs">
          {figure(d.untaxed, h.untaxed)}
          {figure(d.tax, h.tax)}
          {figure(d.total, h.total, "info")}
          {Math.abs(h.open_amount) < 0.005
            ? <div className="card of-kcard iv-k ct-tone-ok"><span className="of-k-label">{d.open}</span><span className="iv-k-fig">{d.nothingOpen}</span></div>
            : figure(d.open, h.open_amount, status === "overdue" ? "bad" : "warn")}
        </div>
      </div>

      <section className="card ib-card" aria-labelledby="iv-lines">
        <div className="ib-rowh">
          <h2 id="iv-lines">{d.lines}</h2>
          <span className="ib-tt">{fill(w.currency, { currency: DEFAULT_CURRENCY })}</span>
        </div>
        {data.lines.length === 0 ? <p className="muted">{d.noLines}</p> : (
          <div className="rc-scroll">
            <table className="rc-table iv-lines">
              <thead>
                <tr>
                  <th scope="col">{d.line.description}</th>
                  <th scope="col" className="rc-n">{d.line.quantity}</th>
                  <th scope="col" className="rc-n">{d.line.price}</th>
                  <th scope="col" className="rc-n">{d.line.discount}</th>
                  <th scope="col">{d.line.taxes}</th>
                  <th scope="col" className="rc-n">{d.line.amount}</th>
                </tr>
              </thead>
              <tbody>
                {data.lines.map((l, i) =>
                  // a section is a heading across the table, a note a line of text; only product lines carry figures
                  l.type === "line_section" ? (
                    <tr key={i} className="iv-section"><th scope="rowgroup" colSpan={6}><bdi>{l.description}</bdi></th></tr>
                  ) : l.type === "line_note" ? (
                    <tr key={i} className="iv-note"><td colSpan={6}><bdi>{l.description}</bdi></td></tr>
                  ) : (
                    <tr key={i}>
                      <td className="iv-desc"><bdi>{l.description}</bdi></td>
                      <td className="rc-n"><span className="num">{l.quantity ?? ""}</span></td>
                      <td className="rc-n"><span className="num">{amountText(l.unit_price, amount)}</span></td>
                      <td className="rc-n"><span className="num">{l.discount ? `${l.discount}%` : ""}</span></td>
                      <td><bdi>{taxesText(l.taxes)}</bdi></td>
                      <td className="rc-n"><span className="num">{amountText(l.amount, amount)}</span></td>
                    </tr>
                  ),
                )}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card ib-card" aria-labelledby="iv-pay">
        <div className="ib-rowh"><h2 id="iv-pay">{d.payments}</h2></div>
        {data.payments.length === 0 ? <p className="muted">{d.noPayments}</p> : (
          <div className="rc-scroll">
            <table className="rc-table">
              <thead>
                <tr>
                  <th scope="col">{d.pay.date}</th>
                  <th scope="col">{d.pay.number}</th>
                  <th scope="col">{d.pay.kind}</th>
                  <th scope="col">{d.pay.journal}</th>
                  <th scope="col" className="rc-n">{d.pay.amount}</th>
                </tr>
              </thead>
              <tbody>
                {data.payments.map((p, i) => (
                  <tr key={i}>
                    <td><span dir="ltr">{day(p.date)}</span></td>
                    <td><bdi dir="ltr">{p.number}</bdi></td>
                    <td>{(d.payKinds as Record<string, string>)[p.kind] ?? p.kind}</td>
                    <td><bdi>{p.journal ?? ""}</bdi></td>
                    <td className="rc-n"><span className="num">{amountText(p.amount, amount)}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {note && (
        <section className="card ib-card" aria-labelledby="iv-narr">
          <h2 id="iv-narr">{d.narration}</h2>
          <p className="iv-text" dir="auto">{note}</p>
        </section>
      )}

      {data.source && (
        <details className="ib-evidence">
          <summary>{w.source}</summary>
          <pre dir="ltr" className="source-text">{sourceText(data.source)}</pre>
        </details>
      )}
    </div>
  );
}
