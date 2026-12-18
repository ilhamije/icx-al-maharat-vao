"use client";

import { useCallback, useState } from "react";
import { apiFetch } from "@/lib/api";
import { fill } from "@/lib/findings";
import { formatRelative } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { countText } from "@/lib/plural";
import { dayLabel, dayTone, duration, num, openDays, stateTone, syncDays, tally, total, type DayCount, type Kpis, type Measure } from "@/lib/kpis";
import { usePolling } from "@/lib/polling";

const POLL_MS = 5 * 60_000;
const ADOPTION_SHOWN = 7; // the days the API sends for the opens (app/kpis.py ADOPTION_DAYS)

// Acceptance & KPIs (SOW section 20, "How we will know it works"): the scope's eleven measures in its order, its target, and what the office's own
// records say today. A measure that cannot be read yet says why. It never says a target is met: the targets are for month 3 of real use.
export function KpiBoard() {
  const { t, lang } = useI18n();
  const k = t.kpis;
  const [data, setData] = useState<Kpis | null>(null);
  const [failed, setFailed] = useState(false);

  const load = useCallback(async (): Promise<boolean> => {
    try {
      const r = await apiFetch("/kpis");
      if (!r.ok) throw new Error(String(r.status));
      setData((await r.json()) as Kpis);
      setFailed(false);
      return true;
    } catch {
      setFailed(true);
      return false;
    }
  }, []);
  usePolling(load, POLL_MS);

  if (!data) {
    return (
      <div className="ct">
        <h1 className="ct-title">{k.title}</h1>
        {failed ? <p className="error" role="alert">{k.loadFailed}</p> : <p className="muted" role="status">…</p>}
      </div>
    );
  }

  const n = tally(data.measures);
  return (
    <div className="ct">
      <header className="ct-head">
        <div>
          <h1 className="ct-title">{k.title}</h1>
          <p className="ct-sub">{k.sub}</p>
        </div>
        <div className="ct-pills">
          <span className="pill ct-tone-ok">{fill(k.tally.measured, { n: n.measured })}</span>
          <span className="pill ct-tone-info">{fill(k.tally.partial, { n: n.partial })}</span>
          <span className="pill ct-tone-warn">{fill(k.tally.notBuilt, { n: n.notBuilt })}</span>
        </div>
      </header>
      <p className="ct-note kp-lede">{k.note}</p>
      {failed && <p className="error" role="alert">{k.loadFailed}</p>}

      <section className="card ct-flush" aria-label={k.title}>
        <div className="table-scroll">
          <table className="ct-table kp-table">
            <thead>
              <tr>
                <th scope="col">{k.cols.measure}</th>
                <th scope="col">{k.cols.target}</th>
                <th scope="col">{k.cols.today}</th>
              </tr>
            </thead>
            <tbody>
              {data.measures.map((m) => (
                <tr key={m.key}>
                  <th scope="row">
                    <div className="kp-name">
                      <b>{k.names[m.key]}</b>
                      <span className={`ct-level ct-tone-${stateTone(m.state)}`}>{k.states[m.state]}</span>
                    </div>
                  </th>
                  <td className="muted">{k.targets[m.key]}</td>
                  <td>
                    {todayText(m)}
                    {m.key === "accuracy" && m.state === "measured" && <Days items={syncDays(m)} label={k.daysLabel} />}
                    {m.key === "adoption" && m.state !== "no_data" && <Days items={openDays(m)} label={k.opensLabel} />}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <p className="ct-note">{fill(k.updated, { time: formatRelative(data.generated_at, lang) })}</p>
    </div>
  );

  // A strip of days: "n of" each day. Quiet when there was nothing to count (no run, or before opens were recorded), green when all of them.
  function Days({ items, label }: { items: DayCount[]; label: string }) {
    return (
      <ul className="kp-days" aria-label={label}>
        {items.map((d) => (
          <li key={d.date} className={`ct-tone-${dayTone(d)}`}>
            <span>{dayLabel(d.date, lang)}</span>
            <b className="num">{d.n === null ? "–" : `${d.n}/${d.of}`}</b>
          </li>
        ))}
      </ul>
    );
  }

  function secs(ms: unknown): string {
    const d = duration(num(ms));
    return fill(d.unit === "s" ? k.units.s : k.units.min, { v: d.value });
  }

  function todayText(m: Measure): string {
    const d = m.data;
    const T = k.today;
    const days = data!.window_days;
    switch (m.key) {
      case "latency": {
        if (m.state === "off") return T.latency_off;
        if (m.state === "no_data") return T.latency_none;
        const untimed = num(d.answered) - num(d.timed);
        const main = fill(T.latency, { timed: num(d.timed), days, p50: secs(d.p50_ms), p95: secs(d.p95_ms), in10: num(d.within_10s), in60: num(d.within_60s) });
        return untimed > 0 ? `${main} · ${countText(T.latency_untimed, untimed, lang)}` : main;
      }
      case "accuracy":
        if (m.state === "off") return T.accuracy_off;
        if (m.state === "no_data") return T.accuracy_none;
        return fill(T.accuracy, { green: num(d.green), runs: num(d.runs), days: data!.sync_days, percent: num(d.percent), errors: num(d.open_errors) });
      case "missions":
        return fill(m.state === "measured" ? T.missions : T.missions_none,
          { onTime: num(d.on_time), closed: num(d.closed_with_due), days, percent: num(d.percent), open: num(d.open), overdue: num(d.overdue), blocked: num(d.blocked_48h) });
      case "adoption":
        return m.state === "no_data" ? fill(T.adoption_none, { of: num(d.of) })
          : fill(T.adoption, { today: num(d.today), of: num(d.of), percent: num(d.percent), days: ADOPTION_SHOWN });
      case "audit":
        return fill(T.audit, { events: num(d.events), days, moves: num(d.mission_events) });
      case "silent_failures":
        if (m.state === "off") return T.silent_off;
        return fill(T.silent_failures, { episodes: total(d.episodes), days, failed: num(d.failed_sends) });
      default:
        return T[m.key];
    }
  }
}
