"use client";

import { useCallback, useEffect, useState } from "react";
import { EvidenceTable } from "@/components/EvidenceTable";
import { Icon } from "@/components/Icon";
import { apiFetch } from "@/lib/api";
import { changeShort, changeTone, PROOF_CHECKS } from "@/lib/boards";
import { footState } from "@/lib/briefing";
import { sparkPoints } from "@/lib/dashboards";
import { chartLines, compareRows, EXEC_PERIODS, execMissingOf, type ExecMoney, type ExecPeriod, type Executive } from "@/lib/executive";
import { fill } from "@/lib/findings";
import { DEFAULT_CURRENCY, formatCompact, formatDate, formatDateTime, formatMoney, formatMonth } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { countText } from "@/lib/plural";

type Failure = "failed" | "noData" | "notOn";
const SW = 84, SH = 28; // the sparklines
const CW = 600, CH = 200; // the chart's drawing box (stretched to the card; the lines keep their width)

function Delta({ pct, none }: { pct: number | null; none: string }) {
  const tone = changeTone(pct);
  if (pct === null || tone === null) return <span className="muted">{none}</span>;
  return <span className={tone === "up" ? "of-k-good" : tone === "down" ? "of-k-bad" : undefined} dir="ltr">{tone === "up" ? "▲" : tone === "down" ? "▼" : "■"} {changeShort(pct)}</span>;
}

// The executive dashboard (the design handoff's S20): sales, purchases, money collected and what is overdue, with 12 months of each, the
// largest customers and the comparison with the same days before. Every figure comes from GET /dashboards/executive, computed by code from
// the copy of Odoo. What the handoff's page has and the data cannot give (margin, regions, payments made, orders) is named, not drawn.
export function ExecutiveView() {
  const { t, lang } = useI18n();
  const x = t.executive;
  const [period, setPeriod] = useState<ExecPeriod>("this_month");
  const [data, setData] = useState<Executive | null>(null);
  const [loading, setLoading] = useState(true);
  const [failure, setFailure] = useState<Failure | null>(null);

  const load = useCallback(async (p: ExecPeriod) => {
    setLoading(true);
    try {
      const res = await apiFetch(`/dashboards/executive?period=${p}`);
      if (!res.ok) {
        setFailure(res.status === 503 ? "notOn" : res.status === 409 ? "noData" : "failed");
        return;
      }
      setData((await res.json()) as Executive);
      setFailure(null);
    } catch {
      setFailure("failed");
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => {
    void load(period);
  }, [load, period]);

  const day = (d: string) => formatDate(`${d}T12:00:00Z`, lang);
  const money = (v: number) => formatMoney(v, null, lang);

  const controls = (
    <div className="ib-controls">
      <div className="seg" role="group" aria-label={x.periodLabel}>
        {EXEC_PERIODS.map((p) => (
          <button key={p} type="button" aria-pressed={period === p} onClick={() => setPeriod(p)}>{x.periods[p]}</button>
        ))}
      </div>
      <button type="button" className="btn btn-quiet" disabled={loading} onClick={() => void load(period)}>{t.overview.money.refresh}</button>
    </div>
  );

  if (!data) {
    return (
      <div className="ib">
        <header className="ib-head">
          <h1 className="ib-title">{x.title}</h1>
          {controls}
        </header>
        {failure ? <p className={failure === "failed" ? "error" : "muted"} role={failure === "failed" ? "alert" : "status"}>{x[failure]}</p>
          : <p className="muted" role="status">{x.loading}</p>}
      </div>
    );
  }

  const lines = chartLines(data.months, CW, CH);
  const state = footState(data);
  const checks = PROOF_CHECKS.filter((c) => data.proof.checks.includes(c));
  const missing = execMissingOf(data);
  const top = data.top_customers;
  const topMax = Math.max(0, ...top.map((c) => c.value));
  const fig = (v: number) => (
    <span className="of-k-fig num" dir="ltr" title={money(v)}>
      <span aria-hidden="true">{formatCompact(v)}<small>{DEFAULT_CURRENCY}</small></span>
      <span className="sr-only">{money(v)}</span>
    </span>
  );
  const tile = (key: "sales" | "purchases" | "collected", tone: string, m: ExecMoney, series: number[]) => {
    const line = sparkPoints(series, SW, SH);
    return (
      <div className={`card of-kcard rc-k ct-tone-${tone}`}>
        <span className="of-k-label">{x.kpi[key]}</span>
        {fig(m.value)}
        <span className="of-k-delta"><Delta pct={m.change_pct} none={x.kpi.noCompare} /> {m.change_pct !== null && x.kpi.vsBefore}</span>
        {line && (
          <svg className="of-k-spark" viewBox={`-2 -2 ${SW + 4} ${SH + 4}`} preserveAspectRatio="none" role="img" aria-label={fill(x.kpi.spark, { name: x.kpi[key] })}>
            <polyline points={line} fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
          </svg>
        )}
      </div>
    );
  };

  return (
    <div className="ib ex">
      <header className="ib-head">
        <div className="ib-head-text">
          <h1 className="ib-title">{x.title}</h1>
          <p className="ib-sub">{fill(x.sub, { from: day(data.date_from), to: day(data.date_to), pfrom: day(data.previous_from), pto: day(data.previous_to) })}</p>
        </div>
        {controls}
      </header>
      {failure === "failed" && <p className="error" role="alert">{x.failed}</p>}

      <div className="of-kcards" aria-busy={loading}>
        {tile("sales", "info", data.sales, data.months.map((m) => m.sales))}
        {tile("purchases", "warn", data.purchases, data.months.map((m) => m.purchases))}
        {tile("collected", "ok", data.collected, data.months.map((m) => m.collected))}
        <div className="card of-kcard rc-k ct-tone-bad">
          <span className="of-k-label">{x.kpi.overdue}</span>
          {fig(data.overdue.value)}
          <span className="of-k-delta">{countText(x.kpi.overdueNow, data.overdue.count, lang)}</span>
        </div>
      </div>

      <div className="ex-grid" aria-busy={loading}>
        <section className="card ib-card" aria-labelledby="ex-chart">
          <div className="ib-rowh">
            <h2 id="ex-chart">{x.chart.title}</h2>
            <span className="ib-tt">{fill(x.chart.sub, { currency: DEFAULT_CURRENCY })}</span>
          </div>
          {lines === null ? <p className="muted">{x.chart.none}</p> : (
            <>
              <div className="ex-chart" dir="ltr">
                <div className="ex-bands" aria-hidden="true">
                  {data.months.map((m) => <i key={m.month} className={m.in_period ? "ex-in" : undefined} />)}
                </div>
                <svg viewBox={`0 -4 ${CW} ${CH + 8}`} preserveAspectRatio="none" role="img" aria-label={x.chart.title}>
                  {[0.25, 0.5, 0.75].map((g) => <line key={g} className="ex-grid-line" x1="0" x2={CW} y1={CH * g} y2={CH * g} vectorEffect="non-scaling-stroke" />)}
                  <polygon className="ex-area" points={`0,${CH} ${lines.sales} ${CW},${CH}`} />
                  <polyline className="ex-sales" points={lines.sales} fill="none" vectorEffect="non-scaling-stroke" />
                  <polyline className="ex-purchases" points={lines.purchases} fill="none" vectorEffect="non-scaling-stroke" />
                </svg>
                <div className="ex-hits">
                  {data.months.map((m) => (
                    <span key={m.month} title={fill(x.chart.label, { month: formatMonth(m.month, lang), sales: money(m.sales), purchases: money(m.purchases) })} />
                  ))}
                </div>
              </div>
              <div className="ex-months" dir="ltr" aria-hidden="true">
                {/* every other month, counted back from this one, so the newest month is always named */}
                {data.months.map((m, i) => <small key={m.month}>{(data.months.length - 1 - i) % 2 === 0 ? formatMonth(m.month, lang) : ""}</small>)}
              </div>
              <p className="ex-legend">
                <span><i className="ex-key ex-key-sales" /> {x.chart.sales}</span>
                <span><i className="ex-key ex-key-purchases" /> {x.chart.purchases}</span>
                {data.months.length > 0 && <span className="muted">{fill(x.chart.soFar, { month: formatMonth(data.months[data.months.length - 1].month, lang) })}</span>}
                <span className="muted">{fill(x.chart.scale, { value: `\u2068${formatCompact(lines.top)} ${DEFAULT_CURRENCY}\u2069` })}</span>
              </p>
            </>
          )}
        </section>

        <section className="card ib-card" aria-labelledby="ex-top">
          <div className="ib-rowh">
            <h2 id="ex-top">{x.top.title}</h2>
            <span className="ib-tt">{fill(x.top.sub, { currency: DEFAULT_CURRENCY })}</span>
          </div>
          {top.length === 0 ? <p className="muted">{x.top.none}</p> : (
            <ol className="ib-hb ex-top">
              {top.map((c) => (
                <li key={c.name} title={`${c.name}: ${money(c.value)}`}>
                  <span className="ib-name" dir="auto">{c.name}</span>
                  <span className="ib-bar" aria-hidden="true"><i style={{ inlineSize: `${topMax > 0 ? Math.max(0, (c.value / topMax) * 100) : 0}%` }} /></span>
                  <b className="num" dir="ltr">{formatCompact(c.value)}</b>
                </li>
              ))}
            </ol>
          )}
          {data.customers_truncated && <p className="ib-note">{x.top.more}</p>}
          {missing.includes("regions") && <p className="ib-lock"><Icon name="lock" size={14} /> {x.missing.regions}</p>}
        </section>
      </div>

      <div className="rc-grid" aria-busy={loading}>
        <section className="card ib-card" aria-labelledby="ex-compare">
          <div className="ib-rowh"><h2 id="ex-compare">{x.compare.title}</h2></div>
          <div className="rc-scroll">
            <table className="rc-table ex-compare">
              <thead>
                <tr><th scope="col">{x.compare.what}</th><th scope="col" className="rc-n">{x.compare.now}</th><th scope="col" className="rc-n">{x.compare.then}</th><th scope="col" className="rc-n">{x.compare.change}</th></tr>
              </thead>
              <tbody>
                {compareRows(data).map((r) => (
                  <tr key={r.key}>
                    <td>{x.compare.rows[r.key]}</td>
                    <td className="rc-n num" dir="ltr" title={r.money ? money(r.now) : undefined}>{r.money ? formatCompact(r.now) : r.now}</td>
                    <td className="rc-n num" dir="ltr" title={r.money ? money(r.then) : undefined}>{r.money ? formatCompact(r.then) : r.then}</td>
                    <td className="rc-n"><Delta pct={r.pct} none="–" /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="ib-note">{fill(x.compare.note, { from: day(data.date_from), to: day(data.date_to), pfrom: day(data.previous_from), pto: day(data.previous_to) })}</p>
        </section>

        <div className="ib-col">
          {missing.length > 0 && (
            <section className="card ib-card" aria-labelledby="ex-missing">
              <div className="ib-rowh"><h2 id="ex-missing">{x.missing.title}</h2></div>
              <ul className="rc-missing">
                {missing.filter((k) => k !== "regions").map((k) => <li key={k}><Icon name="lock" size={14} /> <span>{x.missing[k]}</span></li>)}
              </ul>
            </section>
          )}
          <section className={`card ib-card ib-prov ib-prov-${state}`} aria-labelledby="ex-prov">
            <h2 id="ex-prov"><Icon name={state === "reconciled" ? "check" : "alert"} size={16} /> {state === "reconciled" ? t.boards.prov.title : t.boards.prov.titleNot}</h2>
            <p>
              {data.data.state === "stale" ? fill(t.boards.prov.stale, { time: formatDateTime(data.data.data_time, lang) })
                : data.proof.checked_at ? fill(t.boards.prov.proof, { time: formatDateTime(data.proof.checked_at, lang) }) : t.boards.prov.noProof}
            </p>
            {data.data.state === "ok" && checks.length > 0 && (
              <p className="ib-checks">{checks.map((c) => <span key={c}>{t.boards.prov.checks[c]} ✓</span>)}</p>
            )}
            <p className="ib-note">{x.how}</p>
            <p className="ib-note">{fill(t.boards.prov.generated, { time: formatDateTime(data.generated_at, lang) })}</p>
          </section>
        </div>
      </div>

      <details className="ib-evidence">
        <summary>{x.evidence}</summary>
        {data.evidence.map((e, i) => <EvidenceTable key={i} e={e} />)}
      </details>
    </div>
  );
}
