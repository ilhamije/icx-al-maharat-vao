"use client";

import Link from "next/link";
import { useState } from "react";
import type { Attention } from "@/lib/activity";
import { usePolling } from "@/lib/polling";
import { apiFetch } from "@/lib/api";
import { Nums } from "@/components/Nums";
import { useAuth } from "@/lib/auth";
import { fill, pick, type Finding, type FindingList } from "@/lib/findings";
import { isLate, missionNo, type Needs } from "@/lib/missions";
import { countText, type Forms } from "@/lib/plural";
import { formatRelative } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { needsYou } from "@/lib/officeRooms";
import { newestFirst, type Inbox } from "@/lib/schedules";

const SHOWN = 4;
export const QUEUE_SHOWN = SHOWN; // the unread reports the Dashboard reads for this list
const REFRESH_MS = 15000;

// "Needs you" (scope of work, S01): one list of cards, each with its kind (a pill), a title, one line under it and an Open button. The open
// findings with the highest score come first (each opens itself in the queue or the findings list), then what the system itself needs (the copy of
// Odoo is late, and so on). Between them, this person's missions that wait or run late and their due reminders (2026-12-16), and the reports
// routines delivered to them that they have not opened (2026-12-18). Nothing can be decided from here: Open goes to the page where it is decided.
export function OfficeQueue({ attention, work, reports = null }: { attention: Attention[]; work: Needs | null; reports?: Inbox | null }) {
  const { t, lang } = useI18n();
  const { me } = useAuth();
  const o = t.office;
  const [list, setList] = useState<FindingList | null>(null);
  const [failed, setFailed] = useState(false);
  const caps = me?.capabilities ?? [];
  const canDecide = caps.includes("decide_findings");
  const canSeeFindings = caps.includes("view_findings"); // the ICX admin has the Dashboard but not the findings: no findings, no call to /findings
  const openPath = canDecide ? "/review" : "/alerts";
  // the findings are listed one by one below, so their summary line from the activity feed is left out once the list is in
  const system = needsYou(attention, caps).filter((x) => !(x.key === "review_open" && list));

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
  const tasks = work ? work.missions.length + work.reminders.length : 0;
  const unread = reports?.unread ?? 0;
  const total = open + tasks + unread + system.reduce((s, x) => s + (x.count ?? 1), 0);
  const empty = tasks === 0 && unread === 0 && system.length === 0 && (!list || list.items.length === 0);

  return (
    <section className="card of-needs" aria-labelledby="of-needs-title">
      <div className="of-panel-head">
        <h2 id="of-needs-title">{o.queueTitle}</h2>
        {total > 0 && <span className="of-count num">{total}</span>}
      </div>
      {failed && !list && <p className="error" role="alert">{o.findingsFailed}</p>}
      {list && list.has_demo && <p className="muted small">{o.demoData}</p>}
      {empty ? (
        <p className="muted">{o.queueEmpty}</p>
      ) : (
        <ul className="of-needs-list">
          {list?.items.map((f: Finding) => (
            <li key={f.id} className="of-need">
              <div className="of-need-top">
                <span className="pill sev-low">{o.kind.review}</span>
                <span className={`pill sev-${f.severity}`}>{t.findings.severity[f.severity]}</span>
              </div>
              <strong dir="auto">{pick(lang, f.title_en, f.title_ar)}</strong>
              <span className="of-need-sub"><bdi dir="ltr" className="num">{f.reference}</bdi> · <Nums text={fill(o.findingScore, { score: f.score })} /></span>
              <Link className="btn btn-quiet of-need-open" href={`${openPath}?f=${encodeURIComponent(f.id)}`}>{o.open}</Link>
            </li>
          ))}
          {work?.reminders.slice(0, SHOWN).map((r) => (
            <li key={`r${r.id}`} className="of-need">
              <div className="of-need-top"><span className="pill sev-medium">{o.kind.reminder}</span></div>
              <strong dir="auto">{r.text}</strong>
              <span className="of-need-sub">{formatRelative(r.due_at, lang)}</span>
              <Link className="btn btn-quiet of-need-open" href={r.mission_id === null ? "/missions" : `/missions?m=${r.mission_id}`}>{o.open}</Link>
            </li>
          ))}
          {work?.missions.slice(0, SHOWN).map((x) => (
            <li key={`m${x.id}`} className="of-need">
              <div className="of-need-top">
                <span className="pill sev-low">{o.kind.mission}</span>
                {isLate(x.clock) ? <span className="pill sev-high">{t.missions.clock[x.clock as "overdue" | "escalated"]}</span> : x.status === "waiting" && <span className="pill sev-medium">{t.missions.status.waiting}</span>}
              </div>
              <strong dir="auto">{x.title}</strong>
              <span className="of-need-sub"><bdi dir="ltr" className="num">{missionNo(x.id)}</bdi> · {x.owner?.name ?? t.missions.noOwner}{x.due_at && <> · {formatRelative(x.due_at, lang)}</>}</span>
              <Link className="btn btn-quiet of-need-open" href={`/missions?m=${x.id}`}>{o.open}</Link>
            </li>
          ))}
          {tasks > 0 && (work!.missions.length > SHOWN || work!.reminders.length > SHOWN) && <li><Link className="link" href="/missions">{t.nav.missions}</Link></li>}
          {reports && newestFirst(reports.items).slice(0, SHOWN).map((x) => (
            <li key={`p${x.id}`} className="of-need">
              <div className="of-need-top"><span className="pill sev-low">{o.kind.report}</span></div>
              <strong dir="auto">{x.title}</strong>
              <span className="of-need-sub">{formatRelative(x.created_at, lang)}</span>
              <Link className="btn btn-quiet of-need-open" href={`/reports/${x.id}`}>{o.open}</Link>
            </li>
          ))}
          {unread > SHOWN && <li><Link className="link" href="/reports">{t.nav.reports}</Link></li>}
          {system.map((x) => (
            <li key={x.key} className="of-need">
              <div className="of-need-top"><span className="pill sev-medium">{o.kind.system}</span></div>
              <strong><Nums text={countText((t.activity.attention as Record<string, string | Forms>)[x.key] ?? x.key, x.count ?? 0, lang)} /></strong>
              <Link className="btn btn-quiet of-need-open" href={x.path}>{o.open}</Link>
            </li>
          ))}
        </ul>
      )}
      {list && open > 0 && (
        <p className="of-need-foot">
          <Nums text={countText(o.findingsNeed, list.open_counts.high + list.open_counts.medium, lang)} />
          {list.open_counts.low > 0 && <> <Nums text={fill(o.findingsLow, { n: list.open_counts.low })} /></>}
          {" "}<Link className="link" href="/alerts">{o.allFindings}</Link>
        </p>
      )}
    </section>
  );
}
