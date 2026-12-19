"use client";

import Link from "next/link";
import { useCallback, useState } from "react";
import { FillNodes, RecordNo } from "@/components/FillNodes";
import { RoutinesView } from "@/components/RoutinesView";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatDateTime, formatRelative } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { countText } from "@/lib/plural";
import { usePolling } from "@/lib/polling";
import { INBOX_LIMIT, newestFirst, routineNo, type Inbox } from "@/lib/schedules";

const POLL_MS = 60_000;
export type ReportsTab = "delivered" | "routines";

// Reports (plans/routines-design.md, 2026-12-18): what the office's routines delivered to this person (Delivered, everyone who sees the figures)
// and the routines themselves (Routines, only for those who may set them up: management and the ICX admin). Everything stays in the app.
export function ReportsView({ tab }: { tab: ReportsTab }) {
  const { t } = useI18n();
  const r = t.reports;
  const { me } = useAuth();
  const canManage = me?.capabilities.includes("manage_routines") ?? false;
  const shown: ReportsTab = tab === "routines" && canManage ? "routines" : "delivered";

  return (
    <div className="ib rp">
      <header className="ib-head">
        <div className="ib-head-text">
          <h1 className="ib-title">{r.title}</h1>
          <p className="ib-sub">{r.sub}</p>
        </div>
      </header>
      {canManage && <ReportTabs active={shown} />}
      {shown === "routines" ? <RoutinesView /> : <Delivered />}
    </div>
  );
}

// The two tabs. Links, not buttons, as the invoices' tabs: each tab is its own address, so the back button and a shared link work.
function ReportTabs({ active }: { active: ReportsTab }) {
  const { t } = useI18n();
  const w = t.reports.tabs;
  return (
    <nav className="iv-tabs" aria-label={w.label}>
      <Link href="/reports" aria-current={active === "delivered" ? "page" : undefined}>{w.delivered}</Link>
      <Link href="/reports/routines" aria-current={active === "routines" ? "page" : undefined}>{w.routines}</Link>
    </nav>
  );
}

// My own delivered reports, newest first; the ones I have not opened yet are bold. Opening one marks it read (on its own page).
function Delivered() {
  const { t, lang } = useI18n();
  const d = t.reports.delivered;
  const kinds = t.reports.kinds as Record<string, { name: string } | undefined>;
  const [data, setData] = useState<Inbox | null>(null);
  const [failed, setFailed] = useState(false);

  const load = useCallback(async (): Promise<boolean> => {
    try {
      const res = await apiFetch(`/inbox?limit=${INBOX_LIMIT}`);
      if (!res.ok) throw new Error(String(res.status));
      setData((await res.json()) as Inbox);
      setFailed(false);
      return true;
    } catch {
      setFailed(true);
      return false;
    }
  }, []);
  usePolling(load, POLL_MS);

  return (
    <section className="card ib-card" aria-labelledby="rp-delivered">
      <div className="rp-head">
        <h2 id="rp-delivered">{d.title}</h2>
        {data && <span className={`pill ${data.unread ? "ct-tone-info" : "ct-tone-muted"}`}>{countText(d.unread, data.unread, lang)}</span>}
      </div>
      {failed && <p className="error" role="alert">{d.loadFailed}</p>}
      {!data && !failed && <p className="muted" role="status">{t.shell.loading}</p>}
      {data && data.items.length === 0 && <p className="muted">{d.empty}</p>}
      {data && data.items.length > 0 && (
        <ul className="rp-list">
          {newestFirst(data.items).map((x) => (
            <li key={x.id}>
              <Link className="rp-item" href={`/reports/${x.id}`} data-unread={x.read_at ? undefined : "true"}>
                <span className="rp-item-main">
                  <strong dir="auto">{x.title}</strong>
                  <small className="muted">
                    {kinds[x.kind]?.name ?? x.kind}
                    {x.schedule_id !== null && <> · <FillNodes text={d.from} values={{ routine: <RecordNo text={routineNo(x.schedule_id)} /> }} /></>}
                  </small>
                </span>
                {!x.read_at && <span className="pill ct-tone-info">{d.newLabel}</span>}
                <span className="rp-item-time" title={formatDateTime(x.created_at, lang)}>{formatRelative(x.created_at, lang)}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
      <p className="ib-note">{d.kept}</p>
    </section>
  );
}
