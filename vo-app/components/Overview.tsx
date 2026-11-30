"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { SEVERITIES, fill, type FindingList } from "@/lib/findings";
import { formatDateTime } from "@/lib/format";
import { MoneySummary } from "@/components/MoneySummary";
import { useI18n } from "@/lib/i18n/provider";
import { countText } from "@/lib/plural";
import { severityLink, syncTile } from "@/lib/overview";
import type { Freshness } from "@/lib/sync";

// The first page after sign-in: what is open, what waits for me, and how fresh the data is. Every number links to where it is handled.
export function Overview() {
  const { t, lang } = useI18n();
  const { me } = useAuth();
  const o = t.overview;
  const [open, setOpen] = useState<FindingList | null>(null);
  const [queue, setQueue] = useState<number | null>(null);
  const [fresh, setFresh] = useState<Freshness | null>(null);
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
      const [all, q, f] = await Promise.all([
        get<FindingList>("/findings?limit=1"),
        decides ? get<FindingList>("/review/findings?limit=1") : Promise.resolve(null),
        get<Freshness>("/sync/freshness"),
      ]);
      if (!live) return;
      if (!all) setFailed(true);
      setOpen(all);
      setQueue(q ? q.total : null);
      setFresh(f);
    })();
    return () => { live = false; };
  }, [decides]);

  const tile = syncTile(fresh);
  return (
    <>
      <h1>{o.title}</h1>
      {failed && <p className="error" role="alert">{o.failed}</p>}
      {open?.has_demo && <div className="banner-info" role="note">{t.findings.demoBanner}</div>}

      {seesMoney && <MoneySummary />}

      <section className="card" aria-labelledby="ov-open">
        <h2 id="ov-open">{o.openTitle}</h2>
        <div className="tiles">
          {SEVERITIES.map((s) => (
            <Link key={s} href={severityLink(s)} className={`tile sev-${s}`}>
              <strong dir="ltr">{open ? open.open_counts[s] : "…"}</strong>
              <span>{t.findings.severity[s]}</span>
            </Link>
          ))}
        </div>
      </section>

      {decides && (
        <section className="card" aria-labelledby="ov-mine">
          <h2 id="ov-mine">{o.mineTitle}</h2>
          <p>
            {queue === null ? "…" : queue === 0 ? o.mineNone : countText(o.mineSome, queue, lang)}{" "}
            <Link className="btn-quiet link-btn" href="/review">{t.nav.review}</Link>
          </p>
        </section>
      )}

      <section className="card" aria-labelledby="ov-sync">
        <h2 id="ov-sync">{o.syncTitle}</h2>
        {tile === null ? (
          <p className="muted">…</p>
        ) : (
          <>
            <p className={tile === "stale" ? "error" : tile === "ok" ? "ok" : "muted"}>{o.syncStates[tile]}</p>
            {fresh?.data_time && <p className="muted small">{o.syncTime}: <span dir="ltr">{formatDateTime(fresh.data_time, lang)}</span></p>}
          </>
        )}
      </section>
    </>
  );
}
