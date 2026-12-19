"use client";

import { useCallback, useEffect, useState } from "react";
import { OfficeFeed } from "@/components/OfficeFeed";
import { OfficeHead } from "@/components/OfficeHead";
import { OfficeMoney } from "@/components/OfficeMoney";
import { OfficePulse } from "@/components/OfficePulse";
import { OfficeQueue, QUEUE_SHOWN } from "@/components/OfficeQueue";
import { OfficeRooms } from "@/components/OfficeRooms";
import { OfficeSync } from "@/components/OfficeSync";
import type { Activity } from "@/lib/activity";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";
import { MISSIONS_EVENT, type Needs } from "@/lib/missions";
import { needsCount, needsYou } from "@/lib/officeRooms";
import { syncView } from "@/lib/officeState";
import { usePolling } from "@/lib/polling";
import { INBOX_EVENT, type Inbox } from "@/lib/schedules";
import { canOpen } from "@/lib/screens";
import type { Freshness } from "@/lib/sync";

const POLL_MS = 5000;
const FRESH_MS = 60000;

// The Office: the scope of work's first screen (S01), and nothing else (2026-12-14). Top: greeting, the command bar and whether the books are
// fresh. Then the four numbers of the business. Then the floor of 19 departments on the left, and on the right what needs this person, the
// pulse of the day (today's sales and money collected, 2026-12-14) and the live feed. The earlier designs of this page (the animated floor drawing, the sample office, the Calm/Cyber/Pixel modes, the agent cards) were
// removed on 2026-12-14; the system's own machinery has its page at /activity.
export function OfficeView() {
  const { t } = useI18n();
  const { me } = useAuth();
  const o = t.office;
  const [data, setData] = useState<Activity | null>(null);
  const [failed, setFailed] = useState(false);
  const [fresh, setFresh] = useState<Freshness | null>(null);
  const [work, setWork] = useState<Needs | null>(null);
  const [reports, setReports] = useState<Inbox | null>(null);
  const caps = me?.capabilities ?? [];
  const seesMissions = caps.includes("view_missions");
  const seesReports = caps.includes("view_dashboards");

  const load = useCallback(async (): Promise<boolean> => {
    try {
      const r = await apiFetch("/activity");
      if (!r.ok) throw new Error(String(r.status));
      setData((await r.json()) as Activity);
      setFailed(false);
      return true;
    } catch {
      setFailed(true);
      return false;
    }
  }, []);
  usePolling(load, POLL_MS);

  // How old the copy of the Odoo books is. A failed read says nothing (null), never a state it did not read.
  usePolling(async () => {
    try {
      const r = await apiFetch("/sync/freshness");
      setFresh(r.ok ? ((await r.json()) as Freshness) : null);
      return r.ok;
    } catch {
      return false;
    }
  }, FRESH_MS);

  // My missions that wait, are late or due within a day, and my due reminders (management: also every mission at twice its time). Read again at
  // once when the chat pane confirmed a mission or a reminder (2026-12-18), not a minute later.
  const readWork = useCallback(async (): Promise<boolean> => {
    if (!seesMissions) return true;
    try {
      const r = await apiFetch("/missions/needs");
      if (r.ok) setWork((await r.json()) as Needs);
      return r.ok;
    } catch {
      return false;
    }
  }, [seesMissions]);
  usePolling(readWork, FRESH_MS);
  useEffect(() => {
    const on = () => void readWork();
    window.addEventListener(MISSIONS_EVENT, on);
    return () => window.removeEventListener(MISSIONS_EVENT, on);
  }, [readWork]);

  // The reports routines delivered to me that I have not opened (plans/routines-design.md, 2026-12-18): "Morning briefing ready". Read again at
  // once when one was opened elsewhere. A failed read (or an API without the inbox yet) shows none, never an old count.
  const readReports = useCallback(async (): Promise<boolean> => {
    if (!seesReports) return true;
    try {
      const r = await apiFetch(`/inbox?unread=1&limit=${QUEUE_SHOWN}`);
      setReports(r.ok ? ((await r.json()) as Inbox) : null);
      return r.ok;
    } catch {
      return false;
    }
  }, [seesReports]);
  usePolling(readReports, FRESH_MS);
  useEffect(() => {
    const on = () => void readReports();
    window.addEventListener(INBOX_EVENT, on);
    return () => window.removeEventListener(INBOX_EVENT, on);
  }, [readReports]);

  if (failed && !data) return <p role="alert">{o.failedLoad}</p>;
  if (!data) return <p className="muted">{t.shell.loading}</p>;

  return (
    <div className="office">
      <p className="sr-only">{o.intro}</p>
      <div className="of-top">
        <OfficeHead needs={needsCount(needsYou(data.attention, caps)) + (work ? work.missions.length + work.reminders.length : 0) + (reports?.unread ?? 0)} status={<OfficeSync view={syncView(fresh?.state)} time={fresh?.data_time ?? null} compact />} />
        <OfficeMoney canOpenOverview={canOpen(caps, "/overview")} />
      </div>
      <div className="of-main">
        <OfficeRooms data={data} />
      </div>
      <div className="office-side">
        <OfficeQueue attention={data.attention} work={work} reports={reports} />
        <OfficePulse />
        <OfficeFeed data={data} canOpenActivity={canOpen(caps, "/activity")} />
      </div>
    </div>
  );
}
