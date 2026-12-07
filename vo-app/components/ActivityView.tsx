"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { usePolling } from "@/lib/polling";
import { apiFetch } from "@/lib/api";
import {
  BOX, CHIP, CLUSTER, EDGES, EXAMPLE_ROUTE, MAP, SPECIALISTS, center, chipPos, edgePoints, formatClock, isPlanned, liveEdges, mirrorLeft, mirrorX,
  newEvents, pathFor, routeFor, showExampleOffer, stateRank, toneOf, type Activity, type ActivityEvent, type Fx, type NodeState,
} from "@/lib/activity";
import { fill } from "@/lib/findings";
import { Nums } from "@/components/Nums";
import { countText, type Forms } from "@/lib/plural";
import { formatDateTime } from "@/lib/format";
import { dirFor } from "@/lib/i18n";
import { ROSTER, conceptsFor, isBuilt } from "@/lib/roster";
import { useI18n } from "@/lib/i18n/provider";

const POLL_MS = 5000;
const FX_MS = 2600;

// `embedded`: shown inside the Office, whose side column already lists what needs a person, so that card is not repeated here.
export function ActivityView({ embedded = false }: { embedded?: boolean }) {
  const { t, lang } = useI18n();
  const a = t.activity;
  const [data, setData] = useState<Activity | null>(null);
  const [failed, setFailed] = useState(false);
  const [fx, setFx] = useState<Fx[]>([]);
  const [sel, setSel] = useState<string | null>(null); // the piece whose panel is open
  const [exampleOn, setExampleOn] = useState(false); // an example event is playing (only ever started by the viewer)
  const seen = useRef<Set<string>>(new Set());
  useEffect(() => {
    // a link from the sample office ("see it on Agent activity") opens the panel of that piece; only a piece that exists is accepted
    const piece = new URLSearchParams(window.location.search).get("piece");
    if (piece && (ROSTER as readonly string[]).includes(piece)) setSel(piece);
  }, []);
  const first = useRef(true);
  const reduced = useRef(false);

  const load = useCallback(async (): Promise<boolean> => {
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
      return true;
    } catch {
      setFailed(true);
      return false;
    }
  }, []);

  useEffect(() => {
    reduced.current = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
  }, []);

  usePolling(load, POLL_MS);

  if (failed && !data) return <p role="alert">{a.failedLoad}</p>;
  if (!data) return <p className="muted">{t.shell.loading}</p>;

  const state = (key: string): NodeState => data.nodes.find((n) => n.key === key)?.state ?? "off";
  const nodeLabel = (key: string) => (a.nodes as Record<string, string>)[key] ?? key;
  const stateLabel = (s: NodeState) => a.states[s];
  const live = liveEdges(data.running);
  const rtl = dirFor(lang) === "rtl"; // a right-to-left page reads the map from the right: the flow runs right to left, the text is not flipped
  const stateText = (key: string) => `${nodeLabel(key)}: ${a.shortStates[state(key)]}`;
  const toggle = (key: string) => setSel((cur) => (cur === key ? null : key));
  const nodeProps = (key: string) => ({
    role: "button" as const, tabIndex: 0, "aria-label": stateText(key), "aria-pressed": sel === key,
    onClick: () => toggle(key),
    onKeyDown: (e: React.KeyboardEvent) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        toggle(key);
      }
    },
  });
  function playExample() {
    setExampleOn(true);
    if (!reduced.current) {
      const id = `example#${Date.now()}`;
      setFx((cur) => [...cur, { id, route: EXAMPLE_ROUTE, tone: "info" }]);
      setTimeout(() => setFx((cur) => cur.filter((f) => f.id !== id)), FX_MS + 800);
    }
    setTimeout(() => setExampleOn(false), FX_MS + 1500);
  }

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

      {!embedded && <section className="card" aria-labelledby="act-attn">
        <h2 id="act-attn">{a.attentionTitle}</h2>
        {data.attention.length === 0 ? (
          <p className="muted">{a.attentionNone}</p>
        ) : (
          <ul className="plain">
            {data.attention.map((x) => (
              <li key={x.key}>
                {countText((a.attention as Record<string, string | Forms>)[x.key] ?? x.key, x.count ?? 0, lang)}{" "}
                <Link className="link" href={x.path}>{a.open}</Link>
              </li>
            ))}
          </ul>
        )}
      </section>}

      <section className="card" aria-labelledby="act-map">
        <h2 id="act-map">{a.mapTitle}</h2>
        <p className="muted">{a.live} <Nums text={fill(a.updated, { time: formatClock(data.generated_at, lang) })} /></p>
        {showExampleOffer(data.events) && (
          <p className="muted" role="status">
            {a.exampleOffer}{" "}
            <button type="button" className="linkbtn" onClick={playExample}>{a.exampleButton}</button>
            {exampleOn && <strong className="example-tag"> {a.exampleLabel}. {a.exampleNote}</strong>}
          </p>
        )}
        <div className="actmap">
          {/* The map is a picture of the table below it; the table carries the same facts in words. */}
          <svg viewBox={`0 0 ${MAP.width} ${MAP.height}`} role="group" aria-label={a.mapTitle} style={{ direction: rtl ? "rtl" : "ltr" }}>
            {EDGES.map(([from, to]) => {
              const built = isBuilt(data.nodes, from) && isBuilt(data.nodes, to); // the API says what is built; the pseudo-node "specialists" is in no list, so its connector stays dashed
              const points = edgePoints(from, to).map(([x, y]) => `${mirrorX(x, rtl)},${y}`).join(" ");
              return (
                <polyline key={`${from}>${to}`} points={points}
                  className={`edge ${built ? "" : "edge-dashed"} ${live.has(`${from}>${to}`) ? "live" : ""}`} />
              );
            })}

            {Object.keys(BOX).map((key) => {
              const s = state(key);
              return (
                <g key={key} className={`node st-${s} ${sel === key ? "selected" : ""}`} transform={`translate(${mirrorLeft(BOX[key].x, MAP.nodeW, rtl)} ${BOX[key].y})`} {...nodeProps(key)}>
                  <rect width={MAP.nodeW} height={MAP.nodeH} rx="10" />
                  {s === "off" && <circle cx={MAP.nodeW - 14} cy="14" r="4.5" className="offmark" />}
                  <text x={MAP.nodeW / 2} y="24" textAnchor="middle" className="nl">{nodeLabel(key)}</text>
                  <text x={MAP.nodeW / 2} y="43" textAnchor="middle" className="ns">{a.shortStates[s]}</text>
                </g>
              );
            })}

            <g className="node st-not_built cluster" transform={`translate(${mirrorLeft(CLUSTER.x, CLUSTER.w, rtl)} ${CLUSTER.y})`}>
              <rect width={CLUSTER.w} height={CLUSTER.h} rx="12" />
              <text x={rtl ? 16 : CLUSTER.w - 16} y="24" textAnchor="end" className="nl">{a.specialistsBuilt}</text>
            </g>
            {SPECIALISTS.map((k, i) => (
              <g key={k} className={`node st-${state(k)} chip ${sel === k ? "selected" : ""}`} transform={`translate(${mirrorLeft(chipPos(i).x, CHIP.w, rtl)} ${chipPos(i).y})`} {...nodeProps(k)}>
                <rect width={CHIP.w} height={CHIP.h} rx="8" />
                <text x={CHIP.w / 2} y="25" textAnchor="middle" className="nl">{nodeLabel(k)}</text>
              </g>
            ))}

            {fx.map((f) =>
              f.route.length < 2 ? (
                <circle key={f.id} cx={center(f.route[0], rtl).x} cy={center(f.route[0], rtl).y} r="10" className={`ripple tone-${f.tone}`} />
              ) : (
                <g key={f.id}>
                  <circle r="7" className={`packet tone-${f.tone} ${f.id.startsWith("example") ? "example" : ""}`}>
                    <animateMotion dur={`${FX_MS / 1000}s`} fill="freeze" path={pathFor(f.route, rtl)} />
                  </circle>
                  <circle cx={center(f.route[f.route.length - 1], rtl).x} cy={center(f.route[f.route.length - 1], rtl).y} r="10"
                    className={`ripple late tone-${f.tone}`} />
                </g>
              ),
            )}
          </svg>
        </div>

        <ul className="legend" aria-label={a.legendTitle}>
          <li><span className="swatch swatch-off" aria-hidden="true" /> {a.legendOff}</li>
          <li><span className="swatch swatch-planned" aria-hidden="true" /> {a.legendPlanned}</li>
        </ul>

        <div className="nodepanel" aria-live="polite">
          {sel ? (() => {
            const n = data.nodes.find((x) => x.key === sel);
            const st = state(sel);
            const recent = data.events.filter((e) => e.node === sel).slice(0, 5);
            return (
              <>
                <div className="nodepanel-head">
                  <h3>{nodeLabel(sel)}</h3>
                  <button type="button" className="btn btn-quiet" onClick={() => setSel(null)}>{a.panelClose}</button>
                </div>
                <p><span className={`apill st-${st}`}>{stateLabel(st)}</span></p>
                {conceptsFor(sel).length > 0 && (
                  <p className="muted small">{fill(a.panelConcept, { names: conceptsFor(sel).map((id) => t.office.sim.agents[id]).join(", ") })}</p>
                )}
                {isPlanned(st) ? (
                  <p className="muted">{a.panelPlanned}</p>
                ) : (
                  <>
                    <dl className="facts">
                      <dt>{a.panelLast}</dt><dd className="num">{n?.last_at ? formatClock(n.last_at, lang) : "—"}</dd>
                      <dt>{a.panelCount}</dt><dd className="num">{n?.count ?? 0}</dd>
                    </dl>
                    <h4>{a.panelRecent}</h4>
                    {recent.length === 0 ? <p className="muted">{a.panelNone}</p> : (
                      <ul className="plain">
                        {recent.map((e) => <li key={e.id}><span className="num">{formatDateTime(e.at, lang)}</span> · <Nums text={eventText(e)} /></li>)}
                      </ul>
                    )}
                  </>
                )}
              </>
            );
          })() : <p className="muted">{a.panelHint}</p>}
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
                  <td className="num">{n.last_at ? formatClock(n.last_at, lang) : "—"}</td>
                  <td className="num">{n.count}</td>
                </tr>
              ))}
              <tr>
                <td>{a.othersNotBuilt}</td>
                <td><span className="apill st-not_built">{a.notBuilt}</span></td>
                <td>—</td>
                <td className="num">0</td>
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
                    <td className="num">{formatDateTime(e.at, lang)}</td>
                    <td>{e.process ? (a.processes as Record<string, string>)[e.process] ?? e.process : "—"}</td>
                    <td>{nodeLabel(e.node)}</td>
                    <td>
                      <Nums text={eventText(e)} />{" "}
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
