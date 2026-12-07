"use client";

import { Fragment } from "react";
import { jobText, runningByAgent, type Jobs } from "@/lib/jobs";
import { type Activity, type ActivityEvent, type Fx, type NodeState } from "@/lib/activity";
import { DIM_ROW_MAX, FLOOR, LINKS, PLACES, WALL, floorCenter, floorLeft, floorPath, floorRows, floorX, isSample, wallEvents, type Shape } from "@/lib/office";
import { SvgNums } from "@/components/Nums";
import { fill } from "@/lib/findings";
import { formatDateTime } from "@/lib/format";
import { dirFor } from "@/lib/i18n";
import { useI18n } from "@/lib/i18n/provider";
import { numAnchor } from "@/lib/nums";

const FX_MS = 2600;

function Body({ shape }: { shape: Shape }) {
  if (shape === "circle") return <circle r="26" className="fl-body" />;
  if (shape === "square") return <rect x="-24" y="-24" width="48" height="48" rx="8" className="fl-body" />;
  if (shape === "triangle") return <polygon points="0,-30 28,22 -28,22" className="fl-body" />;
  return <polygon points="0,-31 31,0 0,31 -31,0" className="fl-body" />;
}

// A picture of Agent activity. Every light on it comes from GET /activity; a dot moves only for an event that arrived (or, on a demo
// instance, for a sample event, which carries the sample mark). The table in the List view says the same things in words.
export function OfficeFloor({ data, feed, fx, jobs = null }: { data: Activity; feed: ActivityEvent[]; fx: Fx[]; jobs?: Jobs | null }) {
  const { t, lang } = useI18n();
  const o = t.office;
  const a = t.activity;
  const state = (key: string): NodeState => data.nodes.find((n) => n.key === key)?.state ?? "off";
  const label = (key: string) => (a.nodes as Record<string, string>)[key] ?? key;
  const asleep = (s: NodeState) => s === "quiet" || s === "off";
  const busy = runningByAgent(jobs);
  const rows = floorRows(data.nodes);
  const lit = new Set(rows.lit);
  const chips = [...rows.extra, ...rows.dim].slice(0, DIM_ROW_MAX); // the bottom row: new built pieces first (they show their state), then the planned ones
  const rtl = dirFor(lang) === "rtl"; // a right-to-left page reads the floor from the right: everything is placed mirrored, the text is not flipped
  const X = (x: number) => floorX(x, rtl);

  function line(e: ActivityEvent): string {
    const types = a.types as Record<string, string>;
    let text: string;
    if (e.type === "sync_run") {
      const kind = (t.sync.kinds as Record<string, string>)[String((e.detail as Record<string, unknown> | null)?.run_kind ?? "")] ?? "";
      text = fill(types.sync_run, { kind });
    } else if (e.type === "sync_proof") {
      text = `${types.sync_proof}: ${e.result === "ok" ? types.sync_proof_ok : types.sync_proof_failed}`;
    } else {
      text = types[e.type] ?? e.type; // an event this screen has no words for is shown as it is
    }
    return isSample(e) ? `[${o.sampleTag}] ${text}` : text;
  }

  const wall = wallEvents(feed, WALL.lines);

  return (
    <div className="floor">
      <svg viewBox={`0 0 ${FLOOR.width} ${FLOOR.height}`} role="group" aria-label={o.floorLabel} style={{ direction: rtl ? "rtl" : "ltr" }}>
        {LINKS.filter(([from, to]) => lit.has(from) && lit.has(to)).map(([from, to]) => {
          const f = floorCenter(from, rtl);
          const g = floorCenter(to, rtl);
          return <line key={`${from}>${to}`} x1={f.x} y1={f.y} x2={g.x} y2={g.y}
            className={`fl-edge ${data.running && (from === "source" || from === "worker") ? "live" : ""}`} />;
        })}

        {Object.entries(PLACES).filter(([key]) => lit.has(key)).map(([key, p]) => {
          const s = state(key);
          const j = busy[key];
          const jt = j ? jobText(j) : "";
          const stateText = jt ? `${a.shortStates[s]} · ${jt}` : a.shortStates[s];
          return (
            <g key={key} className={`fl-place st-${s}`} transform={`translate(${X(p.x)} ${p.y})`} role="img" aria-label={`${label(key)}: ${stateText}`}>
              <Body shape={p.shape} />
              {p.agent && (
                <g className={asleep(s) ? "fl-face asleep" : "fl-face"}>
                  <circle cx="-8" cy="-2" r="3" /><circle cx="8" cy="-2" r="3" />
                </g>
              )}
              <text y="52" textAnchor="middle" className="fl-name">{label(key)}</text>
              <text y="68" textAnchor="middle" className="fl-state num">{stateText}</text>
            </g>
          );
        })}

        <text x={X(20)} y="318" className="fl-cap">{o.notBuiltTitle}</text>
        {chips.map((k, i) => {
          const built = rows.extra.includes(k);
          const s = built ? state(k) : "not_built";
          return (
            <g key={k} className={`fl-place st-${s}`} transform={`translate(${floorLeft(20 + i * 121, 110, rtl)} 330)`} role="img" aria-label={`${label(k)}: ${a.shortStates[s]}`}>
              <rect width="110" height="44" rx="8" className={built ? "fl-body" : "fl-dim"} />
              <text x="55" y={built ? 21 : 27} textAnchor="middle" className="fl-name small">{label(k)}</text>
              {built && <text x="55" y="37" textAnchor="middle" className="fl-state">{a.shortStates[s]}</text>}
            </g>
          );
        })}

        <g className="fl-wall">
          <rect x={floorLeft(WALL.x, WALL.w, rtl)} y={WALL.y} width={WALL.w} height={WALL.h} rx="10" className="fl-wallbox" />
          <text x={X(WALL.x + 16)} y={WALL.y + 24} className="fl-cap">{o.wall}</text>
          {wall.length === 0 && <text x={X(WALL.x + 16)} y={WALL.y + 62} className="fl-line">{o.wallEmpty}</text>}
          {wall.map((e, i) => (
            <Fragment key={e.id}>
              <text x={X(WALL.x + 16)} y={WALL.y + 52 + i * 21} className="fl-time num" textAnchor={numAnchor("start", rtl)}>{formatDateTime(e.at, lang)}</text>
              <text x={X(WALL.x + 190)} y={WALL.y + 52 + i * 21} className={`fl-line ${isSample(e) ? "sample" : ""} ${i === wall.length - 1 ? "newest" : ""}`}>
                <SvgNums text={line(e)} />
              </text>
            </Fragment>
          ))}
        </g>

        {fx.map((f) => {
          const route = f.route.filter((k) => k in PLACES);
          if (route.length === 0) return null;
          const end = floorCenter(route[route.length - 1], rtl);
          return route.length < 2 ? (
            <circle key={f.id} cx={end.x} cy={end.y} r="12" className={`ripple tone-${f.tone}`} />
          ) : (
            <g key={f.id}>
              <circle r="8" className={`packet tone-${f.tone}`}>
                <animateMotion dur={`${FX_MS / 1000}s`} fill="freeze" path={floorPath(route, rtl)} />
              </circle>
              <circle cx={end.x} cy={end.y} r="12" className={`ripple late tone-${f.tone}`} />
            </g>
          );
        })}
      </svg>
    </div>
  );
}
