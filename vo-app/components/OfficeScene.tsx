"use client";

import { Fragment, useState } from "react";
import Link from "next/link";
import { Nums, SvgNums } from "@/components/Nums";
import { fill } from "@/lib/findings";
import { dirFor } from "@/lib/i18n";
import { useI18n } from "@/lib/i18n/provider";
import { numAnchor } from "@/lib/nums";
import { CONCEPTS, isBuilt } from "@/lib/roster";
import { AGENT_IDS, DESKS, DESK_H, DESK_W, LINE_END, Sim, clockText, type AgentId, type AgentShape, type SimAgent } from "@/lib/officeSim";
import { docLabel, docShort, entryText, money } from "@/lib/officeSimText";

const W = 1000;

function AgentBody({ shape }: { shape: AgentShape }) {
  if (shape === "circle") return <circle r="16" className="sc-body" />;
  if (shape === "triangle") return <polygon points="0,-19 18,13 -18,13" className="sc-body" />;
  if (shape === "square") return <rect x="-15" y="-15" width="30" height="30" rx="5" className="sc-body" />;
  return <polygon points="0,-20 20,0 0,20 -20,0" className="sc-body" />;
}

// The small mark in the ledger: the shape of the agent that did the work, so the origin is not carried by colour alone.
function Marker({ shape, x, y, color }: { shape: AgentShape | "person"; x: number; y: number; color: string }) {
  const style = { fill: color };
  if (shape === "circle" || shape === "person") return <circle cx={x} cy={y} r="4" style={style} />;
  if (shape === "triangle") return <polygon points={`${x},${y - 5} ${x + 5},${y + 4} ${x - 5},${y + 4}`} style={style} />;
  if (shape === "square") return <rect x={x - 4} y={y - 4} width="8" height="8" style={style} />;
  return <polygon points={`${x},${y - 5} ${x + 5},${y} ${x},${y + 5} ${x - 5},${y}`} style={style} />;
}

const EYE_Y: Record<AgentShape, number> = { circle: -2, triangle: 3, square: -2, diamond: -1 };
const trunc = (s: string, n: number) => (s.length > n ? s.slice(0, n - 1) + "…" : s);

// The sample office, drawn from the simulation (lib/officeSim.ts). `tick` only makes React draw again; everything on screen comes from `sim`.
// In a right-to-left page the whole drawing is placed mirrored (the inbox on the right, the ledger on the left) and the text runs right to left.
export function OfficeScene({ sim, tick, nodes }: { sim: Sim; tick: number; nodes: readonly { key: string; built: boolean }[] }) {
  const { t, lang } = useI18n();
  const s = t.office.sim;
  const rtl = dirFor(lang) === "rtl";
  const X = (x: number) => (rtl ? W - x : x); // a point
  const L = (x: number, w: number) => (rtl ? W - (x + w) : x); // the left edge of a box that begins at x
  const [sel, setSel] = useState<AgentId | null>(null);
  const now = typeof performance === "undefined" ? 0 : performance.now() / 1000;
  void tick;

  function status(a: SimAgent): string {
    const d = a.doc;
    const label = d ? docLabel(s, d.kind, { amt: d.amt, cust: d.cust }) : "";
    switch (a.phase) {
      case "idle": return a.asleep ? (sim.blocked(a) ? s.waiting : s.idle) : s.looking;
      case "toInbox": return s.toInbox;
      case "carry": return fill(s.carry, { label });
      case "read": return fill(s.read, { label });
      case "write": return d?.outcome === "post" ? s.write : s.writeAppr;
      default: return s.handing;
    }
  }

  const inbox = sim.docs.filter((d) => d.state === "inbox" || d.state === "claimed").length;
  const flagged = sim.queue.filter((q) => q.type === "exc").length;
  const waiting = sim.queue.length - flagged;
  const selected = sim.agents.find((a) => a.id === sel);
  const wall = sim.audit.slice(0, 4).reverse();
  const summary = fill(s.summary, { inbox, waiting, flagged, entries: sim.posted });
  const toggle = (id: AgentId) => setSel(sel === id ? null : id);

  return (
    <div className="scene">
      <div className="scene-strip">
        {sim.agents.map((a) => (
          <button key={a.id} type="button" className="scene-chip" aria-pressed={sel === a.id} onClick={() => toggle(a.id)}>
            <i className={`glyph glyph-${a.shape}`} style={{ ["--c" as string]: `var(--c-${a.id})` }} />
            <span><b>{s.agents[a.id]} <span className="sample-tag">{s.concept}</span></b><small><Nums text={status(a)} /></small></span>
          </button>
        ))}
      </div>
      <div className="scene-detail">
        <span className="scene-pick">
          {selected
            ? <Nums text={fill(s.agentLine, { name: s.agents[selected.id], status: status(selected).toLowerCase(), post: selected.stats.post, appr: selected.stats.appr, exc: selected.stats.exc })} />
            : s.pick}
        </span>
        <span><Nums text={summary} /></span>
      </div>
      {selected && (() => {
        const piece = CONCEPTS[selected.id].counterpart;
        const name = piece ? (t.activity.nodes as Record<string, string>)[piece] : "";
        return (
          <p className="concept-line" role="status">
            {piece ? fill(isBuilt(nodes, piece) ? s.conceptBuilt : s.conceptPlanned, { name }) : s.conceptNone}{" "}
            {piece && <Link className="link" href={`/activity?piece=${piece}`}>{s.conceptLink}</Link>}
          </p>
        );
      })()}

      <div className="scroll-x">
        <svg viewBox="0 28 1000 572" role="group" aria-label={t.office.floorLabel} className="scene-svg" style={{ direction: rtl ? "rtl" : "ltr" }}>
          <defs>
            <pattern id="sc-dots" width="20" height="20" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="1" className="sc-dot" /></pattern>
          </defs>
          <rect width="1000" height="600" fill="url(#sc-dots)" />

          <rect className="sc-zone" x={L(20, 140)} y="40" width="140" height="420" rx="10" />
          <text className="sc-zt" x={X(34)} y="62">{s.inbox.toUpperCase()}</text>
          <text className="sc-zn num" x={X(146)} y="62" textAnchor={numAnchor("end", rtl)}>{inbox}</text>

          {AGENT_IDS.map((id) => {
            const a = sim.agents.find((x) => x.id === id)!;
            const dk = DESKS[id];
            return (
              <g key={id}>
                <rect className="sc-zone" x={L(dk.x, DESK_W)} y={dk.y} width={DESK_W} height={DESK_H} rx="10" />
                <text className="sc-zt" x={X(dk.x + 12)} y={dk.y + 20}>{s.agents[id].toUpperCase()}</text>
                <text className="sc-zn" x={X(dk.x + DESK_W - 12)} y={dk.y + 20} textAnchor="end"><SvgNums text={fill(s.done, { n: a.stats.post + a.stats.appr + a.stats.exc })} /></text>
                <text className="sc-st" x={X(dk.x + DESK_W / 2)} y={dk.y + DESK_H - 14} textAnchor="middle"><SvgNums text={trunc(status(a), 30)} /></text>
              </g>
            );
          })}

          <rect className="sc-zone" x={L(696, 284)} y="40" width="284" height="202" rx="10" />
          <text className="sc-zt" x={X(712)} y="62">{s.ledger.toUpperCase()}</text>
          <text className="sc-zn num" x={X(964)} y="62" textAnchor={numAnchor("end", rtl)}>{sim.posted}</text>
          {sim.ledger.map((r, i) => {
            const agent = r.from === "human" ? null : sim.agents.find((a) => a.id === r.from);
            return (
              <g key={`${r.inv}-${i}`}>
                <Marker shape={agent ? agent.shape : "person"} x={X(709)} y={96 + i * 24} color={agent ? `var(--c-${agent.id})` : "var(--text)"} />
                <text className="sc-row num" x={X(719)} y={100 + i * 24} textAnchor={numAnchor("start", rtl)}>{r.inv}</text>
                <text className="sc-cust" x={X(795)} y={100 + i * 24}>{trunc(s.customers[r.cust % s.customers.length], 11)}</text>
                <text className="sc-amt num" x={X(964)} y={100 + i * 24} textAnchor={numAnchor("end", rtl)}>+{money(r.amt)}</text>
              </g>
            );
          })}

          <rect className="sc-zone" x={L(696, 284)} y="258" width="284" height="202" rx="10" />
          <text className="sc-zt" x={X(712)} y="282">{s.approvalDesk.toUpperCase()}</text>
          {sim.queue.slice(0, 12).map((q, i) => {
            const cx = 712 + (i % 6) * 38;
            const cy = 302 + Math.floor(i / 6) * 34;
            const bad = q.type === "exc";
            return (
              <g key={q.id}>
                <rect x={L(cx, 30)} y={cy} width="30" height="24" rx="4" className={bad ? "sc-chit bad" : "sc-chit warn"} />
                {bad ? (
                  <text x={X(cx + 15)} y={cy + 17} textAnchor="middle" className="sc-chitmark">!</text>
                ) : (
                  <>
                    <rect x={L(cx + 7, 16)} y={cy + 7} width="16" height="2" rx="1" className="sc-chitline" />
                    <rect x={L(cx + 7, 11)} y={cy + 12} width="11" height="2" rx="1" className="sc-chitline" />
                  </>
                )}
              </g>
            );
          })}
          <text className="sc-zn" x={X(712)} y="444">{sim.queue.length ? <SvgNums text={fill(s.tray, { a: waiting, f: flagged })} /> : s.trayNone}</text>

          <rect className="sc-zone" x={L(20, 960)} y="480" width="960" height="110" rx="10" />
          <text className="sc-zt" x={X(36)} y="502">{t.office.wall.toUpperCase()}</text>
          {wall.map((e, i) => {
            const y = 524 + i * 20;
            const op = [0.45, 0.62, 0.8, 1][4 - wall.length + i];
            const who = e.who === "human" ? e.name : s.agents[e.who];
            return (
              <Fragment key={e.id}>
                <text className="sc-wt num" x={X(36)} y={y} textAnchor={numAnchor("start", rtl)} style={{ opacity: op }}>{e.t}</text>
                <text className="sc-wa" x={X(104)} y={y} style={{ opacity: op, fill: e.who === "human" ? "var(--text)" : `var(--c-${e.who})` }}>{who}</text>
                <text className="sc-wx" x={X(204)} y={y} style={{ opacity: op }}><SvgNums text={trunc(entryText(s, e), 92)} /></text>
              </Fragment>
            );
          })}

          {sim.agents.map((a) => {
            if (a.phase !== "write" || !a.doc?.outcome) return null;
            const le = LINE_END[a.doc.outcome];
            return <line key={`l-${a.id}`} x1={X(a.x)} y1={a.y} x2={X(le.x)} y2={le.y} className="sc-wline" style={{ ["--c" as string]: `var(--c-${a.id})` }} />;
          })}

          {sim.agents.map((a, i) => {
            const working = a.phase === "read" || a.phase === "write";
            const bob = a.phase === "idle" ? Math.sin(now * (a.asleep ? 1.2 : 2) + a.phaseOffset) * (a.asleep ? 1 : 1.6) : working ? -Math.abs(Math.sin(now * 4 + a.phaseOffset)) * 1.6 : 0;
            const wig = working ? Math.sin(now * 9 + a.phaseOffset) * 1.1 : 0;
            const ey = EYE_Y[a.shape];
            const look = (rtl ? -1 : 1) * a.lx * 2;
            const name = `${s.agents[a.id]}: ${status(a)}`;
            return (
              <g key={a.id} className="sc-agent" transform={`translate(${(X(a.x) + wig).toFixed(1)},${(a.y + bob).toFixed(1)})`}
                style={{ ["--c" as string]: `var(--c-${a.id})` }} role="button" tabIndex={0} aria-label={name} aria-pressed={sel === a.id}
                onClick={() => toggle(a.id)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    toggle(a.id);
                  }
                }}>
                <circle r="37" className={sel === a.id ? "sc-halo on" : "sc-halo"} />
                <circle r="30" className="sc-track" style={{ opacity: working ? 1 : 0 }} />
                {a.phase === "read" && <circle r="26" className="sc-pulse" />}
                <circle r="30" className="sc-ring" transform={rtl ? "scale(-1,1) rotate(-90)" : "rotate(-90)"} strokeDasharray="188.5" strokeDashoffset={(188.5 * (1 - a.prog)).toFixed(1)} style={{ opacity: working ? 1 : 0 }} />
                <AgentBody shape={a.shape} />
                <circle cx={-5 + look} cy={ey + a.ly * 1.6} r="2.5" className={a.asleep ? "sc-eye asleep" : "sc-eye"} />
                <circle cx={5 + look} cy={ey + a.ly * 1.6} r="2.5" className={a.asleep ? "sc-eye asleep" : "sc-eye"} />
                {a.asleep && <text className="sc-zzz" x={rtl ? -18 : 18} y={-20 - Math.abs(Math.sin(now * 1.2 + i)) * 5}>z z</text>}
              </g>
            );
          })}

          {sim.docs.map((d) => {
            const inInbox = d.state === "inbox" || d.state === "claimed";
            return (
              <g key={d.id} className="sc-doc" transform={`translate(${X(d.x).toFixed(1)},${d.y.toFixed(1)}) scale(${d.s.toFixed(2)})`} style={{ ["--c" as string]: `var(--c-${d.kind})` }}>
                <rect x="-11" y="-14" width="22" height="28" rx="4" className="sc-docbody" />
                <rect x="-6" y="-8" width="12" height="2" rx="1" className="sc-dl" />
                <rect x="-6" y="-3" width="12" height="2" rx="1" className="sc-dl" />
                <rect x="-6" y="2" width="8" height="2" rx="1" className="sc-dl" />
                {d.state === "reading" && <rect x="-11" y={-14 + ((Math.sin(now * 5.5) + 1) / 2) * 26} width="22" height="2" className="sc-scan" />}
                {inInbox && (d.kind === "slip" || d.kind === "recon" ? (
                  <text x={rtl ? -17 : 17} y="4" className="sc-dtx num" textAnchor={numAnchor("start", rtl)}>{docShort(s, d)}</text>
                ) : (
                  <text x={rtl ? -17 : 17} y="4" className="sc-dtx">{docShort(s, d)}</text>
                ))}
              </g>
            );
          })}

          {sim.sparks.map((p, i) => (
            <circle key={i} cx={X(p.x).toFixed(1)} cy={p.y.toFixed(1)} r="4.5" className="sc-spark" style={{ fill: p.color }} />
          ))}
        </svg>
      </div>
      <p className="sr-only">{summary} {clockText(sim.clock)}</p>
    </div>
  );
}
