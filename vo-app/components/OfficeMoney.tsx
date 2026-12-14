"use client";

import Link from "next/link";
import { useState } from "react";
import { apiFetch } from "@/lib/api";
import { changeText, comparable, sparkPoints, trendOf, type Breakdown, type Card, type Overview } from "@/lib/dashboards";
import { fill } from "@/lib/findings";
import { DEFAULT_CURRENCY, formatCompact, formatMoney } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { usePolling } from "@/lib/polling";

const EVERY_MS = 5 * 60 * 1000;
// The four numbers the Owner opens first (scope of work, S01): open receivables, sales this month, money collected this month, and cash and bank.
// The scope's fourth tile is containers at sea; there is no shipment data yet (Imports is a planned room), so cash and bank takes its place
// (decided 2026-12-14). Payables and purchases stay on the Overview page.
const SHOWN: Card["id"][] = ["receivables", "sales", "collected", "cash_and_bank"];
// Which way is good news. More receivables is not good news, so its change is told without a colour.
const GOOD_WHEN_UP: Partial<Record<Card["id"], boolean>> = { sales: true, collected: true };
const W = 120, H = 30;

// The money at the top of the Office: four separate cards as in the scope ("15.4M SAR", the change, a line of the last 12 months). From
// GET /dashboards/overview (the same proven figures Ask the Accountant uses; read-only, no model) and, for the lines, the 12 months of
// GET /dashboards/overview/breakdown. Only sales and collected have a monthly history; the other two show no line rather than a made-up one.
// Not configured here (503): the section is left out. No data yet (409): it says so. A failed read says so too; nothing is ever made up.
export function OfficeMoney({ canOpenOverview }: { canOpenOverview: boolean }) {
  const { t, lang } = useI18n();
  const m = t.office.money;
  const labels = t.overview.money;
  const [data, setData] = useState<Overview | null>(null);
  const [months, setMonths] = useState<Breakdown | null>(null);
  const [state, setState] = useState<"loading" | "ok" | "off" | "nodata" | "failed">("loading");

  usePolling(async () => {
    try {
      const r = await apiFetch("/dashboards/overview?period=this_month");
      if (r.status === 503) { setState("off"); return true; }
      if (r.status === 409) { setState("nodata"); return true; }
      if (!r.ok) throw new Error(String(r.status));
      setData((await r.json()) as Overview);
      setState("ok");
      const b = await apiFetch("/dashboards/overview/breakdown?period=this_month");
      if (b.ok) setMonths((await b.json()) as Breakdown); // the lines are extra: without them the cards still stand
      return true;
    } catch {
      setState((s) => (s === "ok" ? s : "failed")); // keep the last good figures on a passing failure
      return false;
    }
  }, EVERY_MS);

  if (state === "off") return null;

  const series = (id: Card["id"]): number[] | null =>
    id === "sales" ? months?.months.map((x) => x.value) ?? null : id === "collected" ? months?.collected_months?.map((x) => x.value) ?? null : null;

  return (
    <section className="of-money" aria-label={m.title}>
      <h2 className="sr-only">{m.title}</h2>
      {state === "loading" && <p className="muted">{labels.loading}</p>}
      {state === "nodata" && <p className="muted">{m.noData}</p>}
      {state === "failed" && !data && <p className="error" role="alert">{m.failed}</p>}
      {data && (
        <div className="of-kcards">
          {SHOWN.map((id) => data.cards.find((c) => c.id === id)).filter((c): c is Card => !!c).map((c) => {
            const trend = trendOf(c.change_pct);
            const good = GOOD_WHEN_UP[c.id];
            const tone = trend === null || trend === "flat" || good === undefined ? "flat" : (trend === "up") === good ? "good" : "bad";
            const exact = formatMoney(c.value, null, lang);
            const points = series(c.id);
            const line = points ? sparkPoints(points, W, H) : null;
            return (
              <div key={c.id} className="card of-kcard">
                <span className="of-k-label">{c.id === "sales" ? m.salesNow : c.id === "collected" ? m.collectedNow : labels.cards[c.id]}</span>
                <span className="of-k-fig num" dir="ltr" title={exact}>
                  <span aria-hidden="true">{formatCompact(c.value)}<small>{DEFAULT_CURRENCY}</small></span>
                  <span className="sr-only">{exact}</span>
                </span>
                <span className={`of-k-delta of-k-${tone}`}>
                  {comparable(c)
                    ? trend === null
                      ? labels.noCompare
                      : fill(m.vsLast, { change: `${trend === "up" ? "▲" : trend === "down" ? "▼" : "■"} ${changeText(c.change_pct as number)}` })
                    : labels.asOfNow}
                </span>
                {c.caveat === "unreconciled_payments_missing" && <span className="of-k-note" title={labels.cashCaveat}>{m.cashShort}<span className="sr-only">: {labels.cashCaveat}</span></span>}
                {line && (
                  <svg className="of-k-spark" viewBox={`-2 -2 ${W + 4} ${H + 4}`} preserveAspectRatio="none" role="img" aria-label={m.spark}>
                    <polyline points={line} fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
                  </svg>
                )}
              </div>
            );
          })}
        </div>
      )}
      {canOpenOverview && data && <Link className="link small of-money-more" href="/overview">{m.details}</Link>}
    </section>
  );
}
