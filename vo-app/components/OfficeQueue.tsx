"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import type { Attention } from "@/lib/activity";
import { usePolling } from "@/lib/polling";
import { apiFetch } from "@/lib/api";
import { Nums } from "@/components/Nums";
import { useAuth } from "@/lib/auth";
import { fill, pick, type Finding, type FindingList } from "@/lib/findings";
import { countText, type Forms } from "@/lib/plural";
import { useI18n } from "@/lib/i18n/provider";
import { canOpen } from "@/lib/screens";

const SHOWN = 5;
const REFRESH_MS = 15000;

// Right column of the Office: what needs a person. The attention list comes from Agent activity; the findings are the open ones with the
// highest score. Reviewers open them in their queue, everyone else in the findings list. Nothing can be decided from here.
export function OfficeQueue({ attention }: { attention: Attention[] }) {
  const { t, lang } = useI18n();
  const { me } = useAuth();
  const o = t.office;
  const [list, setList] = useState<FindingList | null>(null);
  const [failed, setFailed] = useState(false);
  const caps = me?.capabilities ?? [];
  const canDecide = caps.includes("decide_findings");
  const canSeeFindings = caps.includes("view_findings"); // the ICX admin has the Dashboard but not the findings: no findings card, no call to /findings
  const openPath = canDecide ? "/review" : "/alerts";
  // Only what this role can open: a sync problem for the ICX admin, a waiting finding for a role that sees findings (decide -> My queue, else Findings).
  const items = attention.map((x) => (x.key === "review_open" ? { ...x, path: openPath } : x)).filter((x) => canOpen(caps, x.path));

  usePolling(async () => {
    if (!canSeeFindings) return true;
    try {
      const r = await apiFetch(`/findings?state=open&sort=score_desc&limit=${SHOWN}`);
      if (!r.ok) throw new Error(String(r.status));
      setList((await r.json()) as FindingList);
      setFailed(false);
      return true;
    } catch {
      setFailed(true);
      return false;
    }
  }, REFRESH_MS);

  const open = list ? list.open_counts.high + list.open_counts.medium + list.open_counts.low : 0;
  return (
    <aside className="office-queue" aria-label={o.queueTitle}>
      <section className="card">
        <h2>{o.queueTitle}</h2>
        {items.length === 0 ? (
          <p className="muted">{o.queueEmpty}</p>
        ) : (
          <ul className="plain">
            {items.map((x) => (
              <li key={x.key}>
                <Nums text={countText((t.activity.attention as Record<string, string | Forms>)[x.key] ?? x.key, x.count ?? 0, lang)} />{" "}
                <Link className="link" href={x.path}>{o.open}</Link>
              </li>
            ))}
          </ul>
        )}
      </section>

      {canSeeFindings && <section className="card">
        <h2>{o.findingsTitle}{list ? <> (<span className="num">{open}</span>)</> : ""}</h2>
        {list && open > 0 && (
          <p className="muted small" style={{ marginBlockStart: 0 }}>
            <Nums text={countText(o.findingsNeed, list.open_counts.high + list.open_counts.medium, lang)} />
            {list.open_counts.low > 0 && <> <Nums text={fill(o.findingsLow, { n: list.open_counts.low })} /></>}
          </p>
        )}
        {failed && !list && <p className="error" role="alert">{o.findingsFailed}</p>}
        {list && list.items.length === 0 && <p className="muted">{o.findingsEmpty}</p>}
        {list && list.has_demo && <p className="muted small">{o.demoData}</p>}
        <ul className="plain office-findings">
          {list?.items.map((f: Finding) => (
            <li key={f.id}>
              <span className={`pill sev-${f.severity}`}>{t.findings.severity[f.severity]}</span>{" "}
              <strong dir="auto">{pick(lang, f.title_en, f.title_ar)}</strong>
              <small className="muted"> <bdi dir="ltr" className="num">{f.reference}</bdi></small>
            </li>
          ))}
        </ul>
        <div className="row">
          <Link className="btn btn-quiet" href={openPath}>{canDecide ? t.nav.review : o.allFindings}</Link>
          {canDecide && <Link className="btn btn-quiet" href="/alerts">{o.allFindings}</Link>}
        </div>
      </section>}
    </aside>
  );
}
