"use client";

import { barsOf, sharePercent, type Breakdown, type Ranked } from "@/lib/dashboards";
import { fill } from "@/lib/findings";
import { formatDate, formatMoney, formatMonth } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";

const W = 600;
const H = 150;
const TOP = 22; // room above the tallest bar for its value
const BASE = 118; // the baseline
const BAR_W = 34;

function Top({ title, rows, truncated, labelId }: { title: string; rows: Ranked[]; truncated: boolean; labelId: string }) {
  const { t, lang } = useI18n();
  const m = t.overview.money;
  const max = Math.max(0, ...rows.map((r) => r.value));
  return (
    <section aria-labelledby={labelId} style={{ minWidth: 0 }}>
      <h3 id={labelId} style={{ marginBlock: ".2rem .5rem" }}>{title}</h3>
      {rows.length === 0 ? (
        <p className="muted small">{m.topNone}</p>
      ) : (
        <ol className="toplist">
          {rows.map((r) => (
            <li key={r.name}>
              <span className="top-name">{r.name}</span>
              <span className="top-val" dir="ltr">{formatMoney(r.value, null, lang)}</span>
              <span className="top-bar" aria-hidden="true"><span style={{ width: `${sharePercent(r.value, max)}%` }} /></span>
              <span className="muted small top-docs">{fill(m.docs, { n: r.documents })}</span>
            </li>
          ))}
        </ol>
      )}
      {truncated && <p className="muted small">{m.topMore}</p>}
    </section>
  );
}

// The 12-month sales bars and the top 5 customers and suppliers of the chosen period. MoneySummary fetches it after the cards, so the cards are
// never held up, and passes it in here; a failure says so without touching the cards. The evidence panel for these figures lives in MoneySummary.
export function MoneyBreakdown({ data, failed }: { data: Breakdown | null; failed: boolean }) {
  const { t, lang } = useI18n();
  const m = t.overview.money;

  if (failed) return <p className="muted small" role="status">{m.breakdownFailed}</p>;
  if (!data) return null;

  const bars = barsOf(data.months);
  const peak = bars.find((b) => b.peak);
  const step = W / bars.length;
  const money = (v: number) => formatMoney(v, null, lang);
  const periodText = `${formatDate(`${data.date_from}T12:00:00Z`, lang)} – ${formatDate(`${data.date_to}T12:00:00Z`, lang)}`;
  const summary = peak ? fill(m.peakLabel, { month: formatMonth(peak.month, lang), value: money(peak.value) }) : m.noSales;

  return (
    <div style={{ marginBlockStart: "1rem" }}>
      <h3 id="mb-months" style={{ marginBlockEnd: ".2rem" }}>{m.monthsTitle}</h3>
      <p className="muted small" style={{ marginBlock: "0 .4rem" }}>{m.monthsNote}</p>
      <figure className="mbars" dir="ltr" style={{ margin: 0 }}>
        <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-labelledby="mb-months" aria-description={summary} preserveAspectRatio="xMidYMid meet">
          <line x1="0" x2={W} y1={BASE} y2={BASE} className="axis" />
          {bars.map((b, i) => {
            const h = b.h * (BASE - TOP);
            const x = i * step + (step - BAR_W) / 2;
            const tip = fill(m.barLabel, { month: formatMonth(b.month, lang), value: money(b.value) });
            // a month with no sales keeps a thin mark on the baseline, so it reads as "zero here" and not as a missing bar
            const barH = b.value === 0 ? 2 : Math.max(h, 1.5);
            // the value above the tallest bar must stay inside the picture: near an edge it grows inward
            const edge = i >= bars.length - 2 ? "end" : i <= 1 ? "start" : "middle";
            const peakX = edge === "end" ? x + BAR_W : edge === "start" ? x : x + BAR_W / 2;
            return (
              <g key={b.month}>
                <rect x={x} y={BASE - barH} width={BAR_W} height={barH} rx="3"
                  className={`bar${b.current ? " current" : ""}${b.value === 0 ? " zero" : ""}`}>
                  <title>{tip}</title>
                </rect>
                {b.peak && <text x={peakX} y={BASE - h - 6} textAnchor={edge} className="peak">{money(b.value)}</text>}
                {b.label && (
                  <text x={i === 0 ? x : i === bars.length - 1 ? x + BAR_W : x + BAR_W / 2} y={H - 10} className="tick"
                    textAnchor={i === 0 ? "start" : i === bars.length - 1 ? "end" : "middle"}>{formatMonth(b.month, lang)}</text>
                )}
              </g>
            );
          })}
        </svg>
      </figure>
      <p className="visually-hidden">{summary}</p>

      <p className="muted small" style={{ marginBlock: "1rem .2rem" }}><span dir="ltr">{fill(m.topFor, { period: periodText })}</span></p>
      <div className="top-grid">
        <Top title={m.topCustomers} rows={data.top_customers} truncated={data.customers_truncated} labelId="mb-cust" />
        <Top title={m.topSuppliers} rows={data.top_suppliers} truncated={data.suppliers_truncated} labelId="mb-supp" />
      </div>
    </div>
  );
}
