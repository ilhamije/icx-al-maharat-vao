"use client";

import { useCallback, useEffect, useState } from "react";
import { EvidenceTable } from "@/components/EvidenceTable";
import { Icon } from "@/components/Icon";
import { apiFetch } from "@/lib/api";
import { buildTime, changeShort, changeTone, linesOf, PROOF_CHECKS, reconciledState, type Line, type SalesBoard } from "@/lib/boards";
import { barsOf, PERIODS, sharePercent, type Period } from "@/lib/dashboards";
import { fill } from "@/lib/findings";
import { DEFAULT_CURRENCY, formatCompact, formatDate, formatDateTime, formatMoney, formatMonth } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { countText } from "@/lib/plural";

type Failure = "failed" | "noData" | "notOn";
const PILL_TONE = { reconciled: "ok", not_adding_up: "bad", stale: "warn", unproven: "muted" } as const;

function Change({ pct }: { pct: number | null }) {
  const tone = changeTone(pct);
  if (tone === null || pct === null) return null;
  const mark = tone === "up" ? "▲" : tone === "down" ? "▼" : "";
  return <em className={`ib-chg ib-${tone}`} dir="ltr">{mark} {changeShort(pct)}</em>;
}

// The insight board (SOW S13) for sales and customers. Every figure comes from GET /boards/sales, computed by code from the copy of Odoo; the
// "what the numbers say" lines are filled in from those figures, never written by a model. What the SOW's board has and the data cannot give yet
// (items, margins, regions) is named, not drawn empty.
export function InsightBoard() {
  const { t, lang } = useI18n();
  const b = t.boards;
  const [period, setPeriod] = useState<Period>("this_quarter");
  const [data, setData] = useState<SalesBoard | null>(null);
  const [loading, setLoading] = useState(true);
  const [failure, setFailure] = useState<Failure | null>(null);

  const load = useCallback(async (p: Period) => {
    setLoading(true);
    try {
      const r = await apiFetch(`/boards/sales?period=${p}`);
      if (!r.ok) {
        setFailure(r.status === 503 ? "notOn" : r.status === 409 ? "noData" : "failed");
        return;
      }
      setData((await r.json()) as SalesBoard);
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
  // a figure inside a translated sentence is isolated, so "SAR 34,200.00" or "2 s" keeps its order in an Arabic sentence
  const iso = (s: string) => `\u2068${s}\u2069`;
  const room = t.office.rooms.list.bi.name;

  const controls = (
    <div className="ib-controls">
      <label className="ib-period">
        <span className="muted">{b.period}</span>
        <select value={period} onChange={(e) => setPeriod(e.target.value as Period)}>
          {PERIODS.map((p) => <option key={p} value={p}>{t.overview.money.periods[p]}</option>)}
        </select>
      </label>
      <button type="button" className="btn btn-quiet" disabled={loading} onClick={() => void load(period)}>{t.overview.money.refresh}</button>
    </div>
  );

  if (!data) {
    return (
      <div className="ib">
        <header className="ib-head">
          <h1 className="ib-title">{b.title}</h1>
          {controls}
        </header>
        {failure ? <p className={failure === "failed" ? "error" : "muted"} role={failure === "failed" ? "alert" : "status"}>{b[failure]}</p>
          : <p className="muted" role="status">{b.loading}</p>}
      </div>
    );
  }

  const state = reconciledState(data);
  const top = data.top_customers;
  const max = Math.max(0, ...top.map((c) => c.value));
  const bars = barsOf(data.months);
  const lines = linesOf(data);
  const gone = data.stopped.customers;
  const checks = PROOF_CHECKS.filter((c) => data.proof.checks.includes(c));

  const lineText = (l: Line): string => {
    const L = b.lines;
    switch (l.key) {
      case "salesUp":
      case "salesDown":
        return fill(L[l.key], { pct: changeShort(l.pct) });
      case "topShare":
        return fill(L.topShare, { n: l.n, pct: `${l.pct.toFixed(1)}%` });
      case "rise":
      case "fall":
        return fill(L[l.key], { name: l.name, pct: changeShort(l.pct) });
      case "stopped":
        return countText(L.stopped, l.n, lang, { checked: l.checked, value: iso(money(l.value)) });
      case "noneStopped":
        return fill(L.noneStopped, { checked: l.checked });
      default:
        return L[l.key];
    }
  };

  return (
    <div className="ib">
      <header className="ib-head">
        <div className="ib-head-text">
          <h1 className="ib-title">
            {b.title}{" "}
            <span className={`pill ib-pill ct-tone-${PILL_TONE[state]}`}>
              {state === "reconciled" && <Icon name="check" size={14} />} {b.pills[state]}
            </span>
          </h1>
          <p className="ib-sub">
            {fill(b.sub, { from: day(data.date_from), to: day(data.date_to), pfrom: day(data.previous_from), pto: day(data.previous_to), room, time: iso(buildTime(data.build_ms)) })}
          </p>
        </div>
        {controls}
      </header>
      {failure === "failed" && <p className="error" role="alert">{b.failed}</p>}

      <div className="ib-grid" aria-busy={loading}>
        <section className="card ib-card" aria-labelledby="ib-top">
          <div className="ib-rowh">
            <h2 id="ib-top">{b.top.title}</h2>
            <span className="ib-tt">{fill(b.top.sub, { currency: DEFAULT_CURRENCY })}</span>
          </div>
          <p className="ib-total">
            <span className="muted">{b.total}</span>{" "}
            <b className="num" dir="ltr">{money(data.total.value)}</b>{" "}
            <Change pct={data.total.change_pct} />
            <small className="muted"> · {data.total.change_pct === null ? b.noCompare : b.compare}</small>
            <small className="muted"> · {countText(b.documents, data.total.documents, lang)}</small>
          </p>
          {top.length === 0 ? (
            <p className="muted">{b.top.none}</p>
          ) : (
            <ol className="ib-hb">
              {top.map((c) => (
                <li key={c.name} title={`${c.name}: ${money(c.value)}`}>
                  <span className="ib-name" dir="auto">{c.name}</span>
                  <span className="ib-bar" aria-hidden="true"><i style={{ inlineSize: `${sharePercent(c.value, max)}%` }} /></span>
                  <b className="num" dir="ltr">{formatCompact(c.value)}</b>
                  {c.change_pct !== null ? <Change pct={c.change_pct} /> : c.previous === 0 ? <em className="ib-chg muted">{b.top.nothingThen}</em> : <em className="ib-chg" />}
                </li>
              ))}
            </ol>
          )}
          {data.customers_truncated && <p className="ib-note">{b.top.more}</p>}
          <p className="ib-lock"><Icon name="lock" size={14} /> {b.notAvailable}</p>
        </section>

        <div className="ib-col">
          <section className="card ib-card" aria-labelledby="ib-months">
            <div className="ib-rowh">
              <h2 id="ib-months">{b.months.title}</h2>
              <span className="ib-tt">{b.months.sub}</span>
            </div>
            <div className="ib-cols" dir="ltr" role="img" aria-label={b.months.title}>
              {bars.map((m, i) => (
                <div key={m.month} className={`ib-colm${data.months[i]?.in_period ? " ib-in" : ""}`}
                  title={fill(b.months.label, { month: formatMonth(m.month, lang), value: money(m.value) })}>
                  <i style={{ blockSize: `${Math.round(m.h * 100)}%` }} />
                  <small>{m.label ? formatMonth(m.month, lang) : " "}</small>
                </div>
              ))}
            </div>
          </section>
          <section className="card ib-card ib-why" aria-labelledby="ib-why">
            <h2 id="ib-why"><Icon name="spark" size={16} /> {b.lines.title}</h2>
            <ul>
              {lines.map((l, i) => <li key={i} dir="auto">{lineText(l)}</li>)}
            </ul>
            <p className="ib-note">{b.lines.note}</p>
          </section>
        </div>

        <div className="ib-col">
          <section className="card ib-card" aria-labelledby="ib-stopped">
            <div className="ib-rowh">
              <h2 id="ib-stopped">{b.stopped.title}</h2>
              <span className={`pill ${gone.length ? "ct-tone-warn" : "ct-tone-muted"}`}>{gone.length}</span>
            </div>
            {data.stopped.checked > 0 && <p className="ib-note">{fill(b.stopped.sub, { checked: data.stopped.checked })}</p>}
            {data.stopped.checked === 0 ? <p className="muted">{b.stopped.noneChecked}</p> : gone.length === 0 ? <p className="muted">{b.stopped.none}</p> : (
              <ul className="ib-li2">
                {gone.map((c) => (
                  <li key={c.name}>
                    <div><b><bdi>{c.name}</bdi></b>{c.days !== null && <span className="ib-days">{countText(b.stopped.days, c.days, lang)}</span>}</div>
                    <small className="muted">
                      {fill(b.stopped.then, { value: iso(money(c.previous_value)) })}
                      {c.last_invoice && <> · {fill(b.stopped.lastInvoice, { date: day(c.last_invoice) })}</>}
                    </small>
                  </li>
                ))}
              </ul>
            )}
            {!data.stopped.dates_read && <p className="ib-note">{b.stopped.noDates}</p>}
          </section>

          <section className={`card ib-card ib-prov ib-prov-${state}`} aria-labelledby="ib-prov">
            <h2 id="ib-prov"><Icon name={state === "reconciled" ? "check" : "alert"} size={16} /> {state === "reconciled" ? b.prov.title : b.prov.titleNot}</h2>
            <p>
              {data.data.state === "stale" ? fill(b.prov.stale, { time: formatDateTime(data.data.data_time, lang) })
                : data.proof.checked_at ? fill(b.prov.proof, { time: formatDateTime(data.proof.checked_at, lang) }) : b.prov.noProof}
            </p>
            {data.data.state === "ok" && checks.length > 0 && (
              <p className="ib-checks">{checks.map((c) => <span key={c}>{b.prov.checks[c]} ✓</span>)}</p>
            )}
            <p className="ib-checks">
              <span className={data.checks.months_add_up ? undefined : "ct-text-bad"}>
                {data.checks.months_add_up ? `${b.prov.monthsAddUp} ✓` : `${b.prov.monthsOff} ✗`}
              </span>
              <span>{b.prov.how}</span>
            </p>
            <p className="ib-note">{fill(b.prov.generated, { time: formatDateTime(data.generated_at, lang) })}</p>
          </section>
        </div>
      </div>

      <details className="ib-evidence">
        <summary>{b.evidence}</summary>
        {data.evidence.map((e, i) => <EvidenceTable key={i} e={e} />)}
      </details>
    </div>
  );
}
