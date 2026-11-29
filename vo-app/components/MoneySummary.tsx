"use client";

import { useCallback, useEffect, useState } from "react";
import { EvidenceTable } from "@/components/EvidenceTable";
import { MoneyBreakdown } from "@/components/MoneyBreakdown";
import { apiFetch } from "@/lib/api";
import { dataNote } from "@/lib/chat";
import { PERIODS, changeText, comparable, trendOf, type Breakdown, type Overview, type Period } from "@/lib/dashboards";
import { fill } from "@/lib/findings";
import { formatDate, formatDateTime, formatMoney } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";

// The finance summary at the top of the Overview page. It shows only what the five proven metrics give (the same ones Ask the Accountant uses).
// Sales minus purchases is NOT shown as a profit, and a missing comparison is written as "nothing to compare with", never as 0%.
export function MoneySummary() {
  const { t, lang } = useI18n();
  const m = t.overview.money;
  const [period, setPeriod] = useState<Period>("this_month");
  const [data, setData] = useState<Overview | null>(null);
  const [state, setState] = useState<"loading" | "ok" | "failed" | "nodata" | "off">("loading");
  const [breakdown, setBreakdown] = useState<Breakdown | null>(null);
  const [breakdownFailed, setBreakdownFailed] = useState(false);

  const load = useCallback(async (p: Period) => {
    setState("loading");
    try {
      const r = await apiFetch(`/dashboards/overview?period=${p}`);
      if (r.status === 503) return setState("off"); // the mirror is not configured here: leave the section out
      if (r.status === 409) return setState("nodata");
      if (!r.ok) return setState("failed");
      setData((await r.json()) as Overview);
      setState("ok");
    } catch {
      setState("failed");
    }
  }, []);

  useEffect(() => {
    void load(period);
  }, [load, period]);

  // The charts load after the cards and never hold them up; a failure here is its own small note.
  useEffect(() => {
    let live = true;
    setBreakdownFailed(false);
    (async () => {
      try {
        const r = await apiFetch(`/dashboards/overview/breakdown?period=${period}`);
        if (!live) return;
        if (r.status === 503 || r.status === 409) return setBreakdown(null);
        if (!r.ok) return setBreakdownFailed(true);
        setBreakdown((await r.json()) as Breakdown);
      } catch {
        if (live) setBreakdownFailed(true);
      }
    })();
    return () => { live = false; };
  }, [period]);

  if (state === "off") return null;

  const note = data ? dataNote(data.data) : null;
  const time = data?.data.data_time ? formatDateTime(data.data.data_time, lang) : "";
  return (
    <section className="card" aria-labelledby="ov-money">
      <h2 id="ov-money">{m.title}</h2>
      <div className="row">
        <label className="inline-field">
          <span className="muted small">{m.period} </span>
          <select value={period} onChange={(e) => setPeriod(e.target.value as Period)}>
            {PERIODS.map((p) => <option key={p} value={p}>{m.periods[p]}</option>)}
          </select>
        </label>
        <button type="button" className="btn btn-quiet" disabled={state === "loading"} onClick={() => load(period)}>{m.refresh}</button>
      </div>

      {state === "loading" && !data && <p className="muted" role="status">{m.loading}</p>}
      {state === "failed" && <p className="error" role="alert">{m.failed}</p>}
      {state === "nodata" && <p className="muted">{m.noData}</p>}

      {data && state !== "nodata" && (
        <>
          <div className="tiles money-tiles" style={{ marginBlockStart: ".75rem", opacity: state === "loading" ? 0.6 : 1 }}>
            {data.cards.map((c) => {
              const trend = trendOf(c.change_pct);
              return (
                <div key={c.id} className="tile money-tile">
                  <span className="muted small">{m.cards[c.id]}</span>
                  <strong dir="ltr" className="money-fig">{formatMoney(c.value, null, lang)}</strong>
                  {comparable(c) ? (
                    <span className="muted small" dir="auto">
                      {trend === null ? m.noCompare : fill(m.compare, {
                        change: `${trend === "up" ? "▲" : trend === "down" ? "▼" : "■"} ${changeText(c.change_pct as number)}`,
                        from: formatDate(`${data.previous_from}T12:00:00Z`, lang),
                        to: formatDate(`${data.previous_to}T12:00:00Z`, lang),
                      })}
                    </span>
                  ) : (
                    <span className="muted small">{m.asOfNow}</span>
                  )}
                  {c.caveat === "unreconciled_payments_missing" && <span className="muted small">{m.cashCaveat}</span>}
                </div>
              );
            })}
          </div>
          <p className="muted small" style={{ marginBlockEnd: ".3rem" }}>{m.notProfit}</p>
          {note === "stale" && <p className="error" role="status">{fill(m.stale, { time: time || "-" })}</p>}
          {note === "unproven" && <p className="muted small">{m.unproven}</p>}
          {note === "asOf" && <p className="muted small">{fill(m.dataAsOf, { time })}</p>}
          <MoneyBreakdown data={breakdown} failed={breakdownFailed} />
          <details style={{ marginBlockStart: ".6rem" }}>
            <summary>{m.details}</summary>
            {data.cards.flatMap((c) => c.evidence.map((e, i) => <EvidenceTable key={`${c.id}-${i}`} e={e} />))}
            {breakdown?.evidence.map((e, i) => <EvidenceTable key={`breakdown-${i}`} e={e} />)}
          </details>
        </>
      )}
    </section>
  );
}
