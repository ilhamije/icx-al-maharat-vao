"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { apiFetch } from "@/lib/api";
import {
  BOX, BUILT_NODES, CHIP, CLUSTER, EDGES, MAP, SPECIALISTS, center, chipPos, formatClock, liveEdges, newEvents, pathFor, routeFor,
  stateRank, toneOf, type Activity, type ActivityEvent, type Fx, type NodeState,
} from "@/lib/activity";
import { fill } from "@/lib/findings";
import { formatDateTime } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";

const POLL_MS = 5000;
const FX_MS = 2600;

export function ActivityView() {
  const { t, lang } = useI18n();
  const a = t.activity;
  const [data, setData] = useState<Activity | null>(null);
  const [failed, setFailed] = useState(false);
  const [fx, setFx] = useState<Fx[]>([]);
  const seen = useRef<Set<string>>(new Set());
  const first = useRef(true);
  const reduced = useRef(false);

  const load = useCallback(async () => {
    try {
      const r = await apiFetch("/activity");
      if (!r.ok) throw new Error(String(r.status));
      const d = (await r.json()) as Activity;
      setData(d);
      setFailed(false);
      const fresh = newEvents(seen.current, d.events, first.current);
      first.current = false;
      if (fresh.length && !reduced.current) {
        const added = fresh.map((e, i) => ({ id: `${e.id}#${Date.now()}${i}`, route: routeFor(e), tone: toneOf(e.result) }));
        setFx((cur) => [...cur, ...added]);
        setTimeout(() => setFx((cur) => cur.filter((f) => !added.some((x) => x.id === f.id))), FX_MS + 800);
      }
    } catch {
      setFailed(true);
    }
  }, []);

  useEffect(() => {
    reduced.current = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    load();
    const id = setInterval(load, POLL_MS);
    return () => clearInterval(id);
  }, [load]);

  if (failed && !data) return <p role="alert">{a.failedLoad}</p>;
  if (!data) return <p className="muted">{t.shell.loading}</p>;

  const state = (key: string): NodeState => data.nodes.find((n) => n.key === key)?.state ?? "off";
  const nodeLabel = (key: string) => (a.nodes as Record<string, string>)[key] ?? key;
  const stateLabel = (s: NodeState) => a.states[s];
  const live = liveEdges(data.running);

  function eventText(e: ActivityEvent): string {
    const types = a.types as Record<string, string>;
    if (e.type === "sync_run") {
      const d = e.detail as Record<string, number | string> | null;
      const kind = (t.sync.kinds as Record<string, string>)[String(d?.run_kind ?? "")] ?? String(d?.run_kind ?? "");
      const head = fill(types.sync_run, { kind });
      return d ? `${head}: ${fill(types.sync_run_detail, { created: d.created, updated: d.updated, deleted: d.deleted, repaired: d.repaired, errors: d.errors })}` : head;
    }
    if (e.type === "sync_proof") return `${types.sync_proof}: ${e.result === "ok" ? types.sync_proof_ok : types.sync_proof_failed}`;
    if (e.type === "question_asked") {
      // the steps are what the event record holds: how many model steps and which metrics were read (management gets no detail)
      const d = e.detail as { steps?: number; tools?: string[] } | null;
      if (!d) return types.question_asked;
      const tools = d.tools?.length ? d.tools.join(", ") : types.question_no_tools;
      return `${types.question_asked}: ${fill(types.question_detail, { steps: d.steps ?? "?", tools })}`;
    }
    const base = types[e.type] ?? e.type; // an event this screen has no words for is shown as it is
    return e.type === "finding_created" && e.detail?.demo ? `${base} (${a.demo})` : base;
  }

  const rows = [...data.nodes].filter((n) => n.built).sort((x, y) => stateRank(x.state) - stateRank(y.state));

  return (
    <>
      <p className="muted">{a.intro}</p>

      <section className="card" aria-labelledby="act-attn">
        <h2 id="act-attn">{a.attentionTitle}</h2>
        {data.attention.length === 0 ? (
          <p className="muted">{a.attentionNone}</p>
        ) : (
          <ul className="plain">
            {data.attention.map((x) => (
              <li key={x.key}>
                {fill((a.attention as Record<string, string>)[x.key] ?? x.key, { n: x.count ?? "" })}{" "}
                <Link href={x.path}>{a.open}</Link>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="card" aria-labelledby="act-map">
        <h2 id="act-map">{a.mapTitle}</h2>
        <p className="muted">{a.live} <span dir="ltr">{fill(a.updated, { time: formatClock(data.generated_at) })}</span></p>
        <div className="actmap" dir="ltr">
          {/* The map is a picture of the table below it; the table carries the same facts in words. */}
          <svg viewBox={`0 0 ${MAP.width} ${MAP.height}`} role="img" aria-label={a.mapTitle}>
            {EDGES.map(([from, to]) => {
              const f = center(from);
              const g = center(to);
              const built = BUILT_NODES.has(from) && BUILT_NODES.has(to);
              return (
                <line key={`${from}>${to}`} x1={f.x} y1={f.y} x2={g.x} y2={g.y}
                  className={`edge ${built ? "" : "edge-dashed"} ${live.has(`${from}>${to}`) ? "live" : ""}`} />
              );
            })}

            {Object.keys(BOX).map((key) => {
              const s = state(key);
              return (
                <g key={key} className={`node st-${s}`} transform={`translate(${BOX[key].x} ${BOX[key].y})`}>
                  <rect width={MAP.nodeW} height={MAP.nodeH} rx="10" />
                  <text x={MAP.nodeW / 2} y="24" textAnchor="middle" className="nl">{nodeLabel(key)}</text>
                  <text x={MAP.nodeW / 2} y="43" textAnchor="middle" className="ns">{a.shortStates[s]}</text>
                </g>
              );
            })}

            <g className="node st-not_built" transform={`translate(${CLUSTER.x} ${CLUSTER.y})`}>
              <rect width={CLUSTER.w} height={CLUSTER.h} rx="12" />
              <text x="16" y="24" className="nl">{a.specialistsBuilt}</text>
            </g>
            {SPECIALISTS.map((k, i) => (
              <g key={k} className={`node st-${state(k)} chip`} transform={`translate(${chipPos(i).x} ${chipPos(i).y})`}>
                <rect width={CHIP.w} height={CHIP.h} rx="8" />
                <text x={CHIP.w / 2} y="25" textAnchor="middle" className="nl">{nodeLabel(k)}</text>
              </g>
            ))}

            {fx.map((f) =>
              f.route.length < 2 ? (
                <circle key={f.id} cx={center(f.route[0]).x} cy={center(f.route[0]).y} r="10" className={`ripple tone-${f.tone}`} />
              ) : (
                <g key={f.id}>
                  <circle r="7" className={`packet tone-${f.tone}`}>
                    <animateMotion dur={`${FX_MS / 1000}s`} fill="freeze" path={pathFor(f.route)} />
                  </circle>
                  <circle cx={center(f.route[f.route.length - 1]).x} cy={center(f.route[f.route.length - 1]).y} r="10"
                    className={`ripple late tone-${f.tone}`} />
                </g>
              ),
            )}
          </svg>
        </div>
      </section>

      <section className="card" aria-labelledby="act-table">
        <h2 id="act-table">{a.tableTitle}</h2>
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>{a.piece}</th><th>{a.state}</th><th>{a.lastEvent}</th><th>{a.events24}</th></tr>
            </thead>
            <tbody>
              {rows.map((n) => (
                <tr key={n.key}>
                  <td>{nodeLabel(n.key)}</td>
                  <td><span className={`apill st-${n.state}`}>{stateLabel(n.state)}</span></td>
                  <td dir="ltr">{n.last_at ? formatClock(n.last_at) : "—"}</td>
                  <td dir="ltr">{n.count}</td>
                </tr>
              ))}
              <tr>
                <td>{a.othersNotBuilt}</td>
                <td><span className="apill st-not_built">{a.notBuilt}</span></td>
                <td>—</td>
                <td dir="ltr">0</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section className="card" aria-labelledby="act-feed">
        <h2 id="act-feed">{a.feedTitle}</h2>
        {data.events.length === 0 ? (
          <p className="muted">{a.feedEmpty}</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>{a.time}</th><th>{a.process}</th><th>{a.where}</th><th>{a.what}</th></tr>
              </thead>
              <tbody>
                {data.events.map((e) => (
                  <tr key={e.id}>
                    <td dir="ltr">{formatDateTime(e.at, lang)}</td>
                    <td>{e.process ? (a.processes as Record<string, string>)[e.process] ?? e.process : "—"}</td>
                    <td>{nodeLabel(e.node)}</td>
                    <td>
                      {eventText(e)}{" "}
                      {(a.results as Record<string, string>)[e.result] ? (
                        <span className={`apill res-${e.result}`}>{(a.results as Record<string, string>)[e.result]}</span>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
