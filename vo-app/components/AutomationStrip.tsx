"use client";

import { StatCard } from "@/components/StatCard";
import type { Activity } from "@/lib/activity";
import { fill } from "@/lib/findings";
import { useI18n } from "@/lib/i18n/provider";
import { jobCounts, type Jobs } from "@/lib/jobs";

const ICON = {
  agents: ["M12 8V4H8", "M4 8h16v12H4z", "M2 14h2", "M20 14h2", "M15 13v2", "M9 13v2"],
  jobs: ["M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20z", "M12 6v6l4 2"],
  queues: ["M8 6h13", "M8 12h13", "M8 18h13", "M3 6h.01", "M3 12h.01", "M3 18h.01"],
  tools: ["M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"],
};

// The Automation pages at a glance, above the floor, for the roles that have the Automation menu (view_automation). Every figure is real: agents come
// from GET /activity, jobs from GET /jobs. Queues and Tools have no backend yet, so they say so; there is no invented zero. Each card opens its page.
export function AutomationStrip({ data, jobs }: { data: Activity; jobs: Jobs | null }) {
  const { t } = useI18n();
  const s = t.office.strip;
  const built = data.nodes.filter((n) => n.built).length;
  const running = data.nodes.filter((n) => n.state === "running").length;
  const c = jobs ? jobCounts(jobs) : null;
  return (
    <section className="stat-grid automation-strip" aria-label={s.label}>
      <StatCard
        label={s.agents}
        value={fill(s.agentsValue, { built, total: data.nodes.length })}
        hint={fill(s.agentsHint, { running })}
        icon={ICON.agents}
        tone="brand"
        href="/agents"
      />
      <StatCard
        label={s.jobs}
        value={c ? c.running : "…"}
        hint={c ? fill(s.jobsHint, { queued: c.queued, failed: c.failed }) : undefined}
        icon={ICON.jobs}
        tone={c && c.failed > 0 ? "danger" : "brand"}
        href="/jobs"
      />
      <StatCard label={t.nav.queues} value="—" hint={s.notConnected} icon={ICON.queues} tone="warn" href="/queues" />
      <StatCard label={t.nav.tools} value="—" hint={s.notConnected} icon={ICON.tools} tone="warn" href="/tools" />
    </section>
  );
}
