"use client";

import { useEffect, useState } from "react";
import { ListPage } from "@/components/ListPage";
import { SPECIALISTS, type Activity, type ActivityNode } from "@/lib/activity";
import { apiFetch } from "@/lib/api";
import { fill } from "@/lib/findings";
import { formatDateTime } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { jobText, type Job, type Jobs } from "@/lib/jobs";

// The four Automation pages. Agents and Background jobs read what the system really reports; Tools and Queues have no backend yet and show
// an empty state (no invented rows).

async function getJson<T>(path: string): Promise<T | null> {
  try {
    const r = await apiFetch(path);
    return r.ok ? ((await r.json()) as T) : null;
  } catch {
    return null;
  }
}

function useLoaded<T>(path: string): { data: T | null; failed: boolean } {
  const [data, setData] = useState<T | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let live = true;
    getJson<T>(path).then((d) => {
      if (!live) return;
      if (d) setData(d);
      else setFailed(true);
    });
    return () => {
      live = false;
    };
  }, [path]);
  return { data, failed };
}

const AGENT_KEYS: readonly string[] = ["orchestrator", ...SPECIALISTS];

function Facts({ items }: { items: [string, React.ReactNode][] }) {
  return (
    <dl className="facts" style={{ gridTemplateColumns: "1fr" }}>
      {items.map(([k, v]) => (
        <div key={k}>
          <dt>{k}</dt>
          <dd>{v}</dd>
        </div>
      ))}
    </dl>
  );
}

export function AgentsList() {
  const { t, lang } = useI18n();
  const a = t.automation.agents;
  const { data, failed } = useLoaded<Activity>("/activity");
  const name = (n: ActivityNode) => (t.activity.nodes as Record<string, string>)[n.key] ?? n.key;
  const state = (n: ActivityNode) => (t.activity.shortStates as Record<string, string>)[n.state] ?? n.state;
  const kind = (n: ActivityNode) => (AGENT_KEYS.includes(n.key) ? a.kindAgent : a.kindPiece);
  return (
    <ListPage<ActivityNode>
      title={t.nav.agents}
      intro={a.intro}
      rows={data ? data.nodes : null}
      failed={failed}
      rowId={(n) => n.key}
      searchText={(n) => `${name(n)} ${kind(n)} ${state(n)}`}
      statuses={Object.entries(t.activity.shortStates).map(([value, label]) => ({ value, label: label as string }))}
      statusOf={(n) => n.state}
      columns={[
        { key: "name", header: a.colName, cell: (n) => name(n) },
        { key: "kind", header: a.colKind, cell: kind },
        { key: "state", header: a.colState, cell: state },
        { key: "last", header: a.colLast, cell: (n) => (n.last_at ? <span className="num">{formatDateTime(n.last_at, lang)}</span> : <span className="muted">{a.noEvent}</span>) },
        { key: "count", header: a.colEvents, cell: (n) => <span className="num">{n.count}</span> },
      ]}
      detailTitle={name}
      detail={(n) => (
        <>
          {!n.built && <p className="banner-info">{a.plannedNote}</p>}
          <Facts
            items={[
              [a.colKind, kind(n)],
              [a.colState, state(n)],
              [a.colLast, n.last_at ? <span className="num">{formatDateTime(n.last_at, lang)}</span> : a.noEvent],
              [a.colEvents, <span className="num" key="c">{n.count}</span>],
            ]}
          />
        </>
      )}
      empty={{ title: a.noEvent, body: a.intro }}
    />
  );
}

// TODO(api): there is no tool registry yet. When GET /tools exists, load it here and pass the rows; the page, search, filter and drawer are ready.
export function ToolsList() {
  const { t } = useI18n();
  return (
    <ListPage<{ id: string }>
      title={t.nav.tools}
      intro={t.automation.tools.intro}
      rows={[]}
      rowId={(r) => r.id}
      searchText={() => ""}
      columns={[]}
      detailTitle={(r) => r.id}
      detail={() => null}
      empty={{ title: t.automation.tools.emptyTitle, body: t.automation.tools.emptyBody }}
    />
  );
}

// TODO(api): there are no agent queues yet (the job table is shown on Background jobs). When GET /queues exists, load it here.
export function QueuesList() {
  const { t } = useI18n();
  return (
    <ListPage<{ id: string }>
      title={t.nav.queues}
      intro={t.automation.queues.intro}
      rows={[]}
      rowId={(r) => r.id}
      searchText={() => ""}
      columns={[]}
      detailTitle={(r) => r.id}
      detail={() => null}
      empty={{ title: t.automation.queues.emptyTitle, body: t.automation.queues.emptyBody }}
    />
  );
}

export function JobsList() {
  const { t, lang } = useI18n();
  const j = t.automation.jobs;
  const { data, failed } = useLoaded<Jobs>("/jobs");
  const rows: Job[] | null = data ? [...data.running, ...data.queued, ...data.failed, ...data.done] : null;
  const hours = data?.window_hours ?? 24;
  const process = (x: Job) => (t.activity.processes as Record<string, string>)[x.process] ?? x.process;
  const agent = (x: Job) => (t.activity.nodes as Record<string, string>)[x.agent] ?? x.agent;
  const state = (x: Job) => j.states[x.state];
  const when = (iso: string | null) => (iso ? <span className="num">{formatDateTime(iso, lang)}</span> : <span className="muted">-</span>);
  return (
    <ListPage<Job>
      title={t.nav.jobs}
      intro={fill(j.intro, { hours })}
      rows={rows}
      failed={failed}
      rowId={(x) => x.id}
      searchText={(x) => `${process(x)} ${agent(x)} ${state(x)} ${x.step ?? ""} ${x.tool ?? ""}`}
      statuses={(Object.keys(j.states) as (keyof typeof j.states)[]).map((value) => ({ value, label: j.states[value] }))}
      statusOf={(x) => x.state}
      columns={[
        { key: "process", header: j.colProcess, cell: process },
        { key: "agent", header: j.colAgent, cell: agent },
        { key: "state", header: j.colState, cell: state },
        { key: "step", header: j.colStep, cell: (x) => jobText(x) || <span className="muted">-</span> },
        { key: "started", header: j.colStarted, cell: (x) => when(x.started_at ?? x.created_at) },
      ]}
      detailTitle={process}
      detail={(x) => (
        <>
          {x.error && <p className="error" role="alert">{x.error}</p>}
          <Facts
            items={[
              [j.colAgent, agent(x)],
              [j.colState, state(x)],
              [j.detailTool, x.tool ?? "-"],
              [j.colStep, x.step ?? "-"],
              [j.detailProgress, jobText(x) || "-"],
              [j.detailCreated, when(x.created_at)],
              [j.colStarted, when(x.started_at)],
              [j.colFinished, when(x.finished_at)],
            ]}
          />
        </>
      )}
      empty={{ title: fill(j.emptyTitle, { hours }), body: j.emptyBody }}
    />
  );
}
