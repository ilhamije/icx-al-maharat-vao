"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { FailureNote, InvoiceTabs, useAmount, useDay } from "@/components/InvoiceBits";
import { sourceText } from "@/lib/chat";
import { clientName } from "@/lib/client";
import { fill } from "@/lib/findings";
import { DEFAULT_CURRENCY, formatDateTime, formatMoney } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import {
  amountText, balanceSide, fetchPartners, fetchStatement, KINDS, statementFromQuery, statementToQuery,
  type Failure, type Partner, type Statement, type StatementFilters,
} from "@/lib/invoices";

// A customer's or a supplier's statement of account (plans/invoices-design.md, 2026-12-18): the opening balance, every posted line on the
// receivable or payable accounts in the period with the balance carried line by line, and the closing balance. The partner, the side and the
// period live in the address bar. It prints (or saves as PDF) on its own, like the daily briefing.
export function StatementView() {
  const { t, lang } = useI18n();
  const w = t.invoices;
  const s = w.statement;
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const filters = useMemo(() => statementFromQuery((k) => params.get(k)), [params]);
  const [query, setQuery] = useState(filters.q);
  const [found, setFound] = useState<Partner[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [dates, setDates] = useState({ from: filters.from, to: filters.to });
  const [data, setData] = useState<Statement | null>(null);
  const [failure, setFailure] = useState<{ failure: Failure; detail: string | null } | null>(null);
  const [loading, setLoading] = useState(false);
  const [printedAt, setPrintedAt] = useState("");
  const day = useDay();
  const amount = useAmount();

  const go = useCallback((next: StatementFilters) => {
    const qs = statementToQuery(next);
    router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
  }, [router, pathname]);
  useEffect(() => setDates({ from: filters.from, to: filters.to }), [filters.from, filters.to]);

  // The picker: a moment after the last key, the partners whose name or code matches (2 letters at least, as the API asks).
  useEffect(() => {
    const q = query.trim();
    if (filters.partner_id || q.length < 2) {
      setFound(null);
      setSearching(false); // a search cut short by more typing must not leave "Searching…" behind
      return;
    }
    let live = true;
    const id = setTimeout(() => {
      setSearching(true);
      fetchPartners(q, filters.kind).then((r) => {
        if (!live) return;
        setFound(r.ok ? r.data : []);
        setFailure(r.ok ? null : { failure: r.failure, detail: r.detail });
        setSearching(false);
      });
    }, 250);
    return () => {
      live = false;
      clearTimeout(id);
    };
  }, [query, filters.kind, filters.partner_id]);

  useEffect(() => {
    if (!filters.partner_id) {
      setData(null);
      setFailure(null);
      return;
    }
    let live = true;
    setLoading(true);
    fetchStatement(filters).then((r) => {
      if (!live) return;
      if (r.ok) {
        setData(r.data);
        setFailure(null);
        setPrintedAt(new Date().toISOString());
      } else {
        setData(null);
        setFailure({ failure: r.failure, detail: r.detail });
      }
      setLoading(false);
    });
    return () => {
      live = false;
    };
  }, [filters]);

  const pick = (p: Partner) => {
    setQuery("");
    setFound(null);
    go({ ...filters, partner_id: p.id, q: "" });
  };
  // "Change" keeps the side and the period, and starts the picker with the current name
  const change = () => {
    const name = data?.partner.name ?? "";
    setQuery(name);
    setData(null);
    go({ ...filters, partner_id: null, q: name });
  };

  const money = (v: number) => formatMoney(v, null, lang);
  const side = (v: number) => s.side[balanceSide(data?.kind ?? filters.kind, v)];
  const figure = (label: string, v: number, words?: boolean) => (
    <div>
      <small>{label}</small>
      <b title={money(v)}><span className="num">{amountText(v, amount)}</span></b>
      {words && <span className="muted">{side(v)}</span>}
    </div>
  );
  const brand = clientName(lang) || t.shell.brandSub;

  return (
    <div className="ib iv">
      <header className="ib-head iv-noprint">
        <div className="ib-head-text">
          <h1 className="ib-title">{s.title}</h1>
          <p className="ib-sub">{w.sub}</p>
        </div>
        {data && <button type="button" className="btn" onClick={() => window.print()}>{s.print}</button>}
      </header>
      <div className="iv-noprint"><InvoiceTabs active="statement" /></div>

      <section className="card ib-card iv-controls iv-noprint" aria-label={s.title}>
        <div className="iv-bar">
          <div className="seg" role="group" aria-label={w.kind.label}>
            {KINDS.map((k) => (
              <button key={k} type="button" aria-pressed={filters.kind === k} onClick={() => go({ ...filters, kind: k })}>{w.kind[k]}</button>
            ))}
          </div>
          {filters.partner_id ? (
            <p className="iv-chosen">
              <span className="muted">{s.pick}:</span> <b><bdi>{data?.partner.name ?? "…"}</bdi></b>
              {data?.partner.ref && <span className="muted"> · <bdi>{data.partner.ref}</bdi></span>}
              <button type="button" className="btn btn-quiet" onClick={change}>{s.change}</button>
            </p>
          ) : (
            <label className="iv-search">
              <span className="sr-only">{s.pick}</span>
              <input type="search" value={query} placeholder={s.pickHint} dir="auto" maxLength={100} onChange={(e) => setQuery(e.target.value)} aria-describedby="st-found" />
            </label>
          )}
        </div>
        {!filters.partner_id && (
          <div id="st-found" aria-live="polite">
            {searching && <p className="muted small">{s.searching}</p>}
            {found && !searching && found.length === 0 && <p className="muted small">{s.noMatch}</p>}
            {found && found.length > 0 && (
              <ul className="iv-picks">
                {found.map((p) => (
                  <li key={p.id}>
                    <button type="button" onClick={() => pick(p)}>
                      <bdi>{p.name}</bdi>
                      {(p.ref || p.city) && <small className="muted"> · <bdi>{[p.ref, p.city].filter(Boolean).join(" · ")}</bdi></small>}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
        <form
          className="iv-dates"
          onSubmit={(e) => {
            e.preventDefault();
            go({ ...filters, from: dates.from, to: dates.to });
          }}
        >
          <span className="muted small">{s.period}</span>
          <label className="inline-field">
            <span>{w.from}</span>
            <input type="date" value={dates.from} onChange={(e) => setDates({ ...dates, from: e.target.value })} />
          </label>
          <label className="inline-field">
            <span>{w.to}</span>
            <input type="date" value={dates.to} onChange={(e) => setDates({ ...dates, to: e.target.value })} />
          </label>
          <button type="submit" className="btn btn-quiet">{s.show}</button>
          {(filters.from || filters.to) && (
            <button type="button" className="btn btn-quiet" onClick={() => go({ ...filters, from: "", to: "" })}>{w.clear}</button>
          )}
        </form>
      </section>

      {!filters.partner_id && <p className="muted iv-noprint">{s.choose}</p>}
      {failure && <div className="iv-noprint"><FailureNote failure={failure.failure} detail={failure.detail} notFound={s.notFound} /></div>}
      {filters.partner_id && !data && !failure && <p className="muted" role="status">{s.loading}</p>}

      {data && (
        <article className="card iv-paper" aria-labelledby="st-title" aria-busy={loading}>
          <header className="iv-paper-head">
            <div className="iv-paper-who">
              <span className="muted small">{brand}</span>
              <h2 id="st-title">{s.title}</h2>
              <p><b><bdi>{data.partner.name}</bdi></b>{data.partner.ref && <span className="muted"> · <bdi>{data.partner.ref}</bdi></span>}</p>
            </div>
            <p className="iv-paper-period">
              {/* each date is a left-to-right isolate, so "from 01/01/2026 to 18/12/2026" keeps its order in an Arabic sentence */}
              {w.kind[data.kind]} · {fill(s.periodLine, { from: `\u2066${day(data.date_from)}\u2069`, to: `\u2066${day(data.date_to)}\u2069` })}
            </p>
          </header>

          <div className="iv-sum">
            {figure(s.opening, data.opening, true)}
            {figure(s.periodDebit, data.debit)}
            {figure(s.periodCredit, data.credit)}
            {figure(s.closing, data.closing, true)}
          </div>
          <p className="ib-note">{fill(w.currency, { currency: DEFAULT_CURRENCY })}</p>

          <div className="rc-scroll">
            <table className="rc-table iv-st">
              <thead>
                <tr>
                  <th scope="col">{s.cols.date}</th>
                  <th scope="col">{s.cols.number}</th>
                  <th scope="col">{s.cols.description}</th>
                  <th scope="col" className="rc-n">{s.cols.debit}</th>
                  <th scope="col" className="rc-n">{s.cols.credit}</th>
                  <th scope="col" className="rc-n">{s.cols.balance}</th>
                </tr>
              </thead>
              <tbody>
                <tr className="iv-st-edge">
                  <td><span dir="ltr">{day(data.date_from)}</span></td>
                  <td colSpan={4}>{s.openingRow}</td>
                  <td className="rc-n"><span className="num">{amountText(data.opening, amount)}</span></td>
                </tr>
                {data.rows.map((r, i) => (
                  <tr key={i}>
                    <td><span dir="ltr">{day(r.date)}</span></td>
                    <td>{r.move_id ? <Link className="link" href={`/invoices/${r.move_id}`}><bdi dir="ltr">{r.number}</bdi></Link> : <bdi dir="ltr">{r.number}</bdi>}</td>
                    <td className="iv-desc"><bdi>{r.description}</bdi></td>
                    <td className="rc-n"><span className="num">{amountText(r.debit, amount, "blank")}</span></td>
                    <td className="rc-n"><span className="num">{amountText(r.credit, amount, "blank")}</span></td>
                    <td className="rc-n"><span className="num">{amountText(r.balance, amount)}</span></td>
                  </tr>
                ))}
                {data.rows.length === 0 && <tr><td colSpan={6} className="muted">{s.empty}</td></tr>}
                <tr className="iv-st-edge">
                  <td><span dir="ltr">{day(data.date_to)}</span></td>
                  <td colSpan={2}>{s.closingRow} · {side(data.closing)}</td>
                  <td className="rc-n"><span className="num">{amountText(data.debit, amount)}</span></td>
                  <td className="rc-n"><span className="num">{amountText(data.credit, amount)}</span></td>
                  <td className="rc-n"><span className="num">{amountText(data.closing, amount)}</span></td>
                </tr>
              </tbody>
            </table>
          </div>
          {data.truncated && <p className="ib-note">{s.truncated}</p>}
          <p className="ib-note">{s.how}</p>
          {printedAt && <p className="ib-note iv-printed">{fill(s.printed, { time: formatDateTime(printedAt, lang) })}</p>}
          {data.source && (
            <details className="ib-evidence iv-noprint">
              <summary>{w.source}</summary>
              <pre dir="ltr" className="source-text">{sourceText(data.source)}</pre>
            </details>
          )}
        </article>
      )}
    </div>
  );
}
