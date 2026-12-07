"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { MoneySummary } from "@/components/MoneySummary";
import { StatCard } from "@/components/StatCard";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fill, pick, type FindingList } from "@/lib/findings";
import { formatDateTime } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { syncTile, severityLink } from "@/lib/overview";
import { countText } from "@/lib/plural";
import type { Freshness } from "@/lib/sync";

// Icons for the stat cards (24 px grid, line style).
const ICON = {
  inbox: ["M22 12h-6l-2 3h-4l-2-3H2", "M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"],
  alert: ["M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z", "M12 9v4", "M12 17h.01"],
  circle: ["M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20z", "M12 8v4", "M12 16h.01"],
  data: ["M12 3c4.97 0 9 1.34 9 3s-4.03 3-9 3-9-1.34-9-3 4.03-3 9-3z", "M3 6v6c0 1.66 4.03 3 9 3s9-1.34 9-3V6", "M3 12v6c0 1.66 4.03 3 9 3s9-1.34 9-3v-6"],
};

// The first page after sign-in (Orbit-style): a welcome with what waits for me, four stat cards, the money section, and the riskiest open findings.
// Every number is a real count from the API and links to where it is handled.
export function Overview() {
  const { t, lang } = useI18n();
  const { me } = useAuth();
  const o = t.overview;
  const [open, setOpen] = useState<FindingList | null>(null);
  const [queue, setQueue] = useState<number | null>(null);
  const [fresh, setFresh] = useState<Freshness | null>(null);
  const [top, setTop] = useState<FindingList | null>(null);
  const [failed, setFailed] = useState(false);
  const decides = !!me?.capabilities.includes("decide_findings");
  const seesMoney = !!me?.capabilities.includes("view_dashboards");

  useEffect(() => {
    let live = true;
    const get = async <T,>(path: string): Promise<T | null> => {
      try {
        const r = await apiFetch(path);
        return r.ok ? ((await r.json()) as T) : null;
      } catch {
        return null;
      }
    };
    (async () => {
      const [all, q, f, list] = await Promise.all([
        get<FindingList>("/findings?limit=1"),
        decides ? get<FindingList>("/review/findings?limit=1") : Promise.resolve(null),
        get<Freshness>("/sync/freshness"),
        get<FindingList>(decides ? "/review/findings?limit=5" : "/findings?limit=5"),
      ]);
      if (!live) return;
      if (!all) setFailed(true);
      setOpen(all);
      setQueue(q ? q.total : null);
      setFresh(f);
      setTop(list);
    })();
    return () => { live = false; };
  }, [decides]);

  const tile = syncTile(fresh);
  const counts = open?.open_counts;
  const totalOpen = counts ? counts.high + counts.medium + counts.low : null;
  const firstName = me?.full_name?.split(" ")[0] ?? "";
  const waiting = decides ? queue : totalOpen;
  const summary = waiting === null ? "" : decides
    ? (waiting === 0 ? o.mineNone : countText(o.mineSome, waiting, lang))
    : (waiting === 0 ? o.welcome.openNone : countText(o.welcome.openSome, waiting, lang));

  return (
    <>
      <h1 className="sr-only">{t.nav.overview}</h1>

      <section className="welcome" aria-label={t.nav.overview}>
        <div>
          <h2 className="welcome-title">{fill(o.welcome.title, { name: firstName })}</h2>
          <p className="muted" style={{ marginBlockEnd: 0 }}>{summary}</p>
        </div>
        <Link className="btn" href={decides ? "/review" : "/alerts"}>{decides ? t.nav.review : t.nav.alerts}</Link>
      </section>

      {failed && <p className="error" role="alert">{o.failed}</p>}
      {open?.has_demo && <div className="banner-info" role="note">{t.findings.demoBanner}</div>}

      <div className="stat-grid">
        <StatCard
          label={decides ? o.stats.waiting : o.stats.open}
          value={waiting === null ? "…" : waiting}
          hint={o.stats.seeList}
          icon={ICON.inbox}
          tone="brand"
          href={decides ? "/review" : "/alerts"}
        />
        <StatCard label={o.stats.high} value={counts ? counts.high : "…"} hint={t.findings.severity.high} icon={ICON.alert} tone="danger" href={severityLink("high")} />
        <StatCard label={o.stats.medium} value={counts ? counts.medium : "…"} hint={t.findings.severity.medium} icon={ICON.circle} tone="warn" href={severityLink("medium")} />
        <StatCard
          label={o.stats.data}
          value={tile === null ? "…" : o.stats.dataShort[tile]}
          hint={fresh?.data_time ? `${o.syncTime}: ${formatDateTime(fresh.data_time, lang)}` : undefined}
          icon={ICON.data}
          tone="ok"
        />
      </div>

      <div className={seesMoney ? "ov-grid" : "ov-grid ov-single"}>
        {seesMoney && <div className="ov-main"><MoneySummary /></div>}
        <aside className="ov-side" aria-labelledby="ov-top">
          <section className="card">
            <h2 id="ov-top">{o.top.title}</h2>
            {top === null ? (
              <p className="muted">…</p>
            ) : top.items.length === 0 ? (
              <p className="muted">{o.top.none}</p>
            ) : (
              <ul className="top-findings">
                {top.items.map((x) => (
                  <li key={x.id}>
                    <Link href={`${decides ? "/review" : "/alerts"}?f=${x.id}`}>
                      <span className={`pill sev-${x.severity}`}>{t.findings.severity[x.severity]}</span>
                      <span className="tf-main">
                        <strong>{pick(lang, x.title_en, x.title_ar)}</strong>
                        <small className="num">{x.reference}</small>
                      </span>
                      <span className="num score">{x.score}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
            <Link className="btn-quiet link-btn" href="/alerts">{o.top.all}</Link>
          </section>
        </aside>
      </div>
    </>
  );
}
