"use client";

import { useState } from "react";
import { apiFetch } from "@/lib/api";
import { fill } from "@/lib/findings";
import { DEFAULT_CURRENCY, formatCompact, formatMoney } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { countText } from "@/lib/plural";
import { usePolling } from "@/lib/polling";

const EVERY_MS = 5 * 60 * 1000;

type Day = { value: number; count: number; yesterday: number; yesterday_count: number };
type Today = { date: string; yesterday: string; sales: Day; collected: Day };

// The pulse of the day (the design handoff's home screen): sales and money collected today, yesterday beside each. From GET /dashboards/today
// (the same metrics as every other figure; no model). Not configured (503) or no data yet (409): the panel is left out, as the money cards
// above already say why. A failed read says so; nothing is ever made up.
export function OfficePulse() {
  const { t, lang } = useI18n();
  const p = t.office.pulse;
  const [data, setData] = useState<Today | null>(null);
  const [state, setState] = useState<"loading" | "ok" | "off" | "failed">("loading");

  usePolling(async () => {
    try {
      const r = await apiFetch("/dashboards/today");
      if (r.status === 503 || r.status === 409) { setState("off"); return true; }
      if (!r.ok) throw new Error(String(r.status));
      setData((await r.json()) as Today);
      setState("ok");
      return true;
    } catch {
      setState((s) => (s === "ok" ? s : "failed")); // keep the last good figures on a passing failure
      return false;
    }
  }, EVERY_MS);

  if (state === "off" || state === "loading") return null;

  const tile = (label: string, d: Day, forms: typeof p.invoices) => {
    const exact = formatMoney(d.value, null, lang);
    return (
      <div className="of-pulse-tile">
        <span className="of-k-label">{label}</span>
        <span className="of-pulse-fig num" dir="ltr" title={exact}>
          <span aria-hidden="true">{formatCompact(d.value)}<small>{DEFAULT_CURRENCY}</small></span>
          <span className="sr-only">{exact}</span>
        </span>
        <span className="of-pulse-sub">{countText(forms, d.count, lang)}</span>
        <span className="of-pulse-sub" title={formatMoney(d.yesterday, null, lang)}>
          {fill(p.yesterday, { value: `⁨${formatCompact(d.yesterday)} ${DEFAULT_CURRENCY}⁩` })}
        </span>
      </div>
    );
  };

  return (
    <section className="card of-pulse" aria-labelledby="of-pulse-title">
      <div className="of-panel-head">
        <h2 id="of-pulse-title">{p.title}</h2>
      </div>
      {state === "failed" && !data && <p className="error" role="alert">{p.failed}</p>}
      {data && (
        <>
          <div className="of-pulse-tiles">
            {tile(p.sales, data.sales, p.invoices)}
            {tile(p.collected, data.collected, p.payments)}
          </div>
          <p className="of-pulse-how">{p.how}</p>
        </>
      )}
    </section>
  );
}
