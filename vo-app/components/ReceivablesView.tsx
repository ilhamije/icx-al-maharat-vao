"use client";

import { useCallback, useEffect, useState } from "react";
import { EvidenceTable } from "@/components/EvidenceTable";
import { Icon } from "@/components/Icon";
import { apiFetch } from "@/lib/api";
import { changeShort, changeTone, PROOF_CHECKS } from "@/lib/boards";
import { footState } from "@/lib/briefing";
import { sparkPoints } from "@/lib/dashboards";
import { fill } from "@/lib/findings";
import { DEFAULT_CURRENCY, formatCompact, formatDate, formatDateTime, formatMoney } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { countText } from "@/lib/plural";
import { agingBars, bucketAmount, daysTone, missingOf, type Receivables } from "@/lib/receivables";

type Failure = "failed" | "noData" | "notOn";
// the handoff's aging colours, mint to rose (the full colours); the toned-down colours draw one red scale instead (office.css, data-bucket)
const BAR_TONE = { "1_30": "ok", "31_60": "info", "61_90": "warn", over_90: "bad" } as const;
const SW = 84, SH = 28;

// Accounting & collections (the design handoff's S17): what customers owe, by age and by customer, and what came in. Every figure comes from
// GET /receivables, computed by code from the copy of Odoo with the chat's metrics. What the handoff's screen has and the data cannot give
// (receipts review, bank reconciliation, customer reminders) is named, not drawn empty.
export function ReceivablesView() {
  const { t, lang } = useI18n();
  const r = t.receivables;
  const [data, setData] = useState<Receivables | null>(null);
  const [loading, setLoading] = useState(true);
  const [failure, setFailure] = useState<Failure | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiFetch("/receivables");
      if (!res.ok) {
        setFailure(res.status === 503 ? "notOn" : res.status === 409 ? "noData" : "failed");
        return;
      }
      setData((await res.json()) as Receivables);
      setFailure(null);
    } catch {
      setFailure("failed");
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => {
    void load();
  }, [load]);

  const day = (d: string) => formatDate(`${d}T12:00:00Z`, lang);
  const money = (v: number) => formatMoney(v, null, lang);
  // a figure inside a translated sentence is isolated, so "SAR 7,500.00" keeps its order in an Arabic sentence
  const iso = (s: string) => `⁨${s}⁩`;
  const refresh = <button type="button" className="btn btn-quiet" disabled={loading} onClick={() => void load()}>{t.overview.money.refresh}</button>;

  if (!data) {
    return (
      <div className="ib">
        <header className="ib-head">
          <h1 className="ib-title">{r.title}</h1>
          {refresh}
        </header>
        {failure ? <p className={failure === "failed" ? "error" : "muted"} role={failure === "failed" ? "alert" : "status"}>{r[failure]}</p>
          : <p className="muted" role="status">{r.loading}</p>}
      </div>
    );
  }

  const bars = agingBars(data.buckets);
  const tone = changeTone(data.collected.change_pct);
  const line = sparkPoints(data.collected_months.map((m) => m.value), SW, SH);
  const state = footState(data);
  const checks = PROOF_CHECKS.filter((c) => data.proof.checks.includes(c));
  const missing = missingOf(data);
  const fig = (v: number) => (
    <span className="of-k-fig num" dir="ltr" title={money(v)}>
      <span aria-hidden="true">{formatCompact(v)}<small>{DEFAULT_CURRENCY}</small></span>
      <span className="sr-only">{money(v)}</span>
    </span>
  );

  return (
    <div className="ib rc">
      <header className="ib-head">
        <div className="ib-head-text">
          <h1 className="ib-title">{r.title}</h1>
          <p className="ib-sub">{fill(r.sub, { date: day(data.date) })}</p>
        </div>
        {refresh}
      </header>
      {failure === "failed" && <p className="error" role="alert">{r.failed}</p>}

      <div className="of-kcards" aria-busy={loading}>
        <div className="card of-kcard rc-k ct-tone-bad">
          <span className="of-k-label">{r.kpi.overdue}</span>
          {fig(data.overdue)}
          <span className="of-k-delta">{countText(r.kpi.overdueDocs, data.overdue_documents, lang)}</span>
        </div>
        <div className="card of-kcard rc-k ct-tone-info">
          <span className="of-k-label">{r.kpi.today}</span>
          {fig(data.collected_today.value)}
          <span className="of-k-delta">{countText(r.kpi.payments, data.collected_today.payments, lang)}</span>
        </div>
        <div className="card of-kcard rc-k ct-tone-ok">
          <span className="of-k-label">{r.kpi.month}</span>
          {fig(data.collected.value)}
          <span className={`of-k-delta${tone === "up" ? " of-k-good" : tone === "down" ? " of-k-bad" : ""}`} title={`${day(data.date_from)} – ${day(data.date_to)} · ${day(data.previous_from)} – ${day(data.previous_to)}`}>
            {data.collected.change_pct === null ? r.kpi.noCompare : (
              <><span dir="ltr">{tone === "up" ? "▲" : tone === "down" ? "▼" : "■"} {changeShort(data.collected.change_pct)}</span>{" "}
                {r.kpi.against}</>
            )}
          </span>
          {line && (
            <svg className="of-k-spark" viewBox={`-2 -2 ${SW + 4} ${SH + 4}`} preserveAspectRatio="none" role="img" aria-label={r.kpi.spark}>
              <polyline points={line} fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
            </svg>
          )}
        </div>
        <div className="card of-kcard rc-k ct-tone-muted">
          <span className="of-k-label">{r.kpi.notDue}</span>
          {fig(bucketAmount(data.buckets, "not_due"))}
          <span className="of-k-delta">{r.kpi.notDueSub}</span>
        </div>
      </div>

      <div className="rc-grid" aria-busy={loading}>
        <div className="ib-col">
          <section className="card ib-card" aria-labelledby="rc-aging">
            <div className="ib-rowh">
              <h2 id="rc-aging">{r.aging.title}</h2>
              <span className="ib-tt">{fill(r.aging.sub, { currency: DEFAULT_CURRENCY })}</span>
            </div>
            <ol className="ib-hb rc-aging">
              {bars.map((b) => (
                <li key={b.key} title={`${r.aging.buckets[b.key]}: ${money(b.amount)} · ${countText(r.aging.invoices, b.documents, lang)}`}>
                  <span className="ib-name">{r.aging.buckets[b.key]}</span>
                  <span className={`ib-bar rc-bar ct-tone-${BAR_TONE[b.key]}`} data-bucket={b.key} aria-hidden="true"><i style={{ inlineSize: `${b.pct}%` }} /></span>
                  <b className="num" dir="ltr">{formatCompact(b.amount)}</b>
                  <small className="muted">{countText(r.aging.invoices, b.documents, lang)}</small>
                </li>
              ))}
            </ol>
            <p className="ib-total rc-open">{fill(r.aging.open, { value: iso(money(data.open)) })}</p>
            <p className="ib-note">{r.aging.note}</p>
          </section>

          <section className="card ib-card" aria-labelledby="rc-debtors">
            <div className="ib-rowh">
              <h2 id="rc-debtors">{r.debtors.title}</h2>
              <span className="ib-tt">{fill(r.debtors.sub, { currency: DEFAULT_CURRENCY })}</span>
            </div>
            {data.debtors.length === 0 ? <p className="muted">{r.debtors.none}</p> : (
              <div className="rc-scroll">
                <table className="rc-table">
                  <thead>
                    <tr><th scope="col">{r.debtors.customer}</th><th scope="col" className="rc-n">{r.debtors.amount}</th><th scope="col" className="rc-n">{r.debtors.oldest}</th></tr>
                  </thead>
                  <tbody>
                    {data.debtors.map((d) => (
                      <tr key={d.name}>
                        <td><bdi>{d.name}</bdi> <small className="muted">· {countText(r.aging.invoices, d.documents, lang)}</small></td>
                        <td className="rc-n num" dir="ltr" title={money(d.overdue)}>{formatCompact(d.overdue)}</td>
                        <td className="rc-n">
                          {d.days !== null && (
                            <span className={`pill ct-tone-${daysTone(d.days)} rc-days`} title={d.oldest_due ? day(d.oldest_due) : undefined}>
                              {countText(r.debtors.days, d.days, lang)}
                            </span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {data.top_share_pct !== null && data.debtors.length > 1 && (
              <p className="ib-note">{fill(r.debtors.share, { n: data.debtors.length, pct: `${data.top_share_pct.toFixed(1)}%` })}</p>
            )}
            {data.more_debtors && <p className="ib-note">{r.debtors.more}</p>}
            {!data.dates_read && <p className="ib-note">{r.debtors.noDates}</p>}
          </section>
        </div>

        <div className="ib-col">
          {missing.length > 0 && (
            <section className="card ib-card" aria-labelledby="rc-missing">
              <h2 id="rc-missing">{r.missing.title}</h2>
              <ul className="rc-missing">
                {missing.map((k) => <li key={k}><Icon name="lock" size={14} /> <span>{r.missing[k]}</span></li>)}
              </ul>
            </section>
          )}

          <section className={`card ib-card ib-prov ib-prov-${state}`} aria-labelledby="rc-prov">
            <h2 id="rc-prov"><Icon name={state === "reconciled" ? "check" : "alert"} size={16} /> {state === "reconciled" ? t.boards.prov.title : t.boards.prov.titleNot}</h2>
            <p>
              {data.data.state === "stale" ? fill(t.boards.prov.stale, { time: formatDateTime(data.data.data_time, lang) })
                : data.proof.checked_at ? fill(t.boards.prov.proof, { time: formatDateTime(data.proof.checked_at, lang) }) : t.boards.prov.noProof}
            </p>
            {data.data.state === "ok" && checks.length > 0 && (
              <p className="ib-checks">{checks.map((c) => <span key={c}>{t.boards.prov.checks[c]} ✓</span>)}</p>
            )}
            <p className="ib-note">{r.how}</p>
            <p className="ib-note">{fill(t.boards.prov.generated, { time: formatDateTime(data.generated_at, lang) })}</p>
          </section>
        </div>
      </div>

      <details className="ib-evidence">
        <summary>{r.evidence}</summary>
        {data.evidence.map((e, i) => <EvidenceTable key={i} e={e} />)}
      </details>
    </div>
  );
}
