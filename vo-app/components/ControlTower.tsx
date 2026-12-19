"use client";

import Link from "next/link";
import { useCallback, useState } from "react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { barPercent, formatSpend, healthTone, levelTone, spendTone, type ControlTower as Tower, type Health } from "@/lib/control";
import { fill } from "@/lib/findings";
import { formatDate, formatDateTime, formatRelative } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { countText } from "@/lib/plural";
import { usePolling } from "@/lib/polling";
import type { RoomId } from "@/lib/officeRooms";

const POLL_MS = 60_000;

// The control tower (SOW S15): what waits for approval, how far each action is trusted, what the AI costs against its caps, the health of every
// part, and one switch that pauses paid AI calls and alert emails. Every line comes from GET /control-tower; a part that is not built says so.
export function ControlTower() {
  const { t, lang } = useI18n();
  const c = t.control;
  const { me } = useAuth();
  const caps = me?.capabilities ?? [];
  const [data, setData] = useState<Tower | null>(null);
  const [failed, setFailed] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [switching, setSwitching] = useState(false);
  const [switchFailed, setSwitchFailed] = useState(false);

  const load = useCallback(async (): Promise<boolean> => {
    try {
      const r = await apiFetch("/control-tower");
      if (!r.ok) throw new Error(String(r.status));
      setData((await r.json()) as Tower);
      setFailed(false);
      return true;
    } catch {
      setFailed(true);
      return false;
    }
  }, []);
  usePolling(load, POLL_MS);

  async function setPaused(paused: boolean) {
    setSwitching(true);
    setSwitchFailed(false);
    try {
      const r = await apiFetch("/control-tower/pause", { method: "POST", body: JSON.stringify({ paused }) });
      if (!r.ok) throw new Error(String(r.status));
      setConfirming(false);
      await load();
    } catch {
      setSwitchFailed(true);
    } finally {
      setSwitching(false);
    }
  }

  if (!data) {
    return (
      <div className="ct">
        <h1 className="ct-title">{c.title}</h1>
        {failed ? <p className="error" role="alert">{c.loadFailed}</p> : <p className="muted" role="status">…</p>}
      </div>
    );
  }

  const health = Object.fromEntries(data.health.map((h) => [h.key, h])) as Record<string, Health | undefined>;
  const model = health.model;
  const canPause = caps.includes("pause_office");
  const openPath = caps.includes("decide_findings") ? "/review" : "/alerts";
  const roomName = (id: string) => (t.office.rooms.list as Record<string, { name: string } | undefined>)[id as RoomId]?.name ?? id;

  return (
    <div className="ct">
      <header className="ct-head">
        <div>
          <h1 className="ct-title">{c.title}</h1>
          <p className="ct-sub">{c.sub}</p>
        </div>
        <div className="ct-pills">
          {data.paused.paused && <span className="pill ct-tone-bad">{c.paused}</span>}
          {model && <span className={`pill ct-tone-${healthTone(model.state)}`}>{c.pills[`model_${model.state === "ok" ? "ok" : model.state === "bad" ? "bad" : "off"}`]}</span>}
          <span className="pill ct-tone-muted">{c.pills.fallback_none}</span>
          {canPause && !confirming && (
            data.paused.paused ? (
              <button type="button" className="btn" disabled={switching} onClick={() => void setPaused(false)}>{c.resume}</button>
            ) : (
              <button type="button" className="btn btn-danger" disabled={switching} onClick={() => setConfirming(true)} title={c.pauseHelp}>{c.pause}</button>
            )
          )}
        </div>
      </header>

      {confirming && (
        <div className="card ct-confirm" role="alertdialog" aria-label={c.pause}>
          <p>{c.pauseConfirm}</p>
          <div className="row">
            <button type="button" className="btn btn-danger" disabled={switching} onClick={() => void setPaused(true)}>{c.pauseYes}</button>
            <button type="button" className="btn btn-quiet" disabled={switching} onClick={() => setConfirming(false)}>{c.pauseNo}</button>
          </div>
        </div>
      )}
      {switchFailed && <p className="error" role="alert">{c.switchFailed}</p>}
      {data.paused.paused && (
        <p className="banner ct-banner" role="status">
          {fill(c.pausedBy, { name: data.paused.by ?? "-", time: data.paused.at ? formatDateTime(data.paused.at, lang) : "-" })}
        </p>
      )}
      {failed && <p className="error" role="alert">{c.loadFailed}</p>}

      <div className="ct-grid">
        <section className="card ct-approvals" aria-labelledby="ct-approvals">
          <div className="ct-rowh">
            <h2 id="ct-approvals">{c.approvals.title}</h2>
            <span className={`pill ${data.approvals.waiting ? "ct-tone-warn" : "ct-tone-muted"}`}>{countText(c.approvals.waiting, data.approvals.waiting, lang)}</span>
          </div>
          <p className="ct-note">{c.approvals.note}</p>
          {data.approvals.waiting === 0 ? (
            <p className="muted">{c.approvals.empty}</p>
          ) : data.approvals.items === null ? (
            <p className="muted">{c.approvals.countOnly}</p>
          ) : (
            <ul className="ct-apv-list">
              {data.approvals.items.map((a) => (
                <li key={a.id} className="ct-apv">
                  <div className="ct-rowh">
                    <span className="pill ct-tone-info">{t.office.rooms.list.audit.name}</span>
                    <small className="muted">{c.approvals.forReviewer}{a.demo ? ` · ${c.approvals.demo}` : ""}</small>
                  </div>
                  <b dir="auto">{lang === "ar" ? a.title_ar : a.title_en}</b>
                  <small className="muted"><bdi dir="ltr" className="num">{a.reference}</bdi> · {formatRelative(a.created_at, lang)}</small>
                  <Link className="btn btn-quiet ct-apv-open" href={`${openPath}?f=${encodeURIComponent(a.finding_id)}`}>{c.approvals.open}</Link>
                </li>
              ))}
            </ul>
          )}
        </section>

        <div className="ct-col">
          <section className="card ct-flush" aria-labelledby="ct-autonomy">
            <div className="ct-rowh ct-pad">
              <h2 id="ct-autonomy">{c.autonomy.title}</h2>
              <span className="ct-note">{c.autonomy.sub}</span>
            </div>
            <div className="table-scroll">
              <table className="ct-table">
                <thead>
                  <tr><th scope="col">{c.autonomy.action}</th><th scope="col">{c.autonomy.level}</th><th scope="col">{c.autonomy.evidence}</th></tr>
                </thead>
                <tbody>
                  {data.autonomy.map((a) => (
                    <tr key={a.action}>
                      <td>{c.autonomy.actions[a.action as keyof typeof c.autonomy.actions] ?? a.action}</td>
                      <td><span className={`ct-level ct-tone-${levelTone(a.level)}`}>{c.autonomy.levels[a.level]}</span></td>
                      <td className="muted">{evidenceText(a.action, a.level, a.evidence)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <div className="ct-pair">
            <section className="card" aria-labelledby="ct-spend">
              <div className="ct-rowh">
                <h2 id="ct-spend">{c.spend.title}</h2>
                <span className="ct-note">{c.spend.sub}</span>
              </div>
              {data.spend.departments.length === 0 && <p className="muted">{c.spend.none}</p>}
              {data.spend.departments.map((d) => (
                <div key={d.department} className="ct-bar-row">
                  <span>{roomName(d.department)}</span>
                  <div className="ct-bar" role="img" aria-label={`${roomName(d.department)}: ${d.percent ?? 0}%`}>
                    <i className={`ct-tone-${spendTone(d)}`} style={{ inlineSize: `${barPercent(d.percent)}%` }} />
                  </div>
                  <b className="num">{d.percent === null ? "-" : `${Math.round(d.percent)}%`}</b>
                  <small className="muted ct-bar-of">
                    {fill(c.spend.of, { spent: formatSpend(d.spent, lang), cap: formatSpend(d.cap, lang) })}
                    {" · "}{countText(c.spend.calls, d.calls, lang)}
                    {d.blocked && <> · <span className="ct-text-bad">{c.spend.reached}</span></>}
                  </small>
                </div>
              ))}
              <p className="ct-note ct-today">
                {fill(c.spend.today, { spent: formatSpend(data.spend.today.spent, lang), cap: formatSpend(data.spend.today.cap, lang) })}
                {data.spend.today.blocked && <> · <span className="ct-text-bad">{c.spend.reached}</span></>}
              </p>
              {data.spend.people.length > 0 && (
                <details className="ct-people">
                  <summary>{c.spend.byPerson}</summary>
                  <ul>
                    {data.spend.people.map((p) => (
                      <li key={p.user_id}><span dir="auto">{p.name}</span> <span className="muted">{formatSpend(p.spent, lang)} · {countText(c.spend.calls, p.calls, lang)}</span></li>
                    ))}
                  </ul>
                </details>
              )}
              <p className="ct-note">{fill(c.spend.prices, { date: formatDate(data.spend.prices_as_of, lang), rate: data.spend.sar_per_usd.toFixed(2) })}</p>
            </section>

            <section className="card" aria-labelledby="ct-health">
              <h2 id="ct-health">{c.health.title}</h2>
              <ul className="ct-checks">
                {data.health.map((h) => (
                  <li key={h.key} className={`ct-check ct-tone-${healthTone(h.state)}`}>
                    <i aria-hidden="true" />
                    <span>{healthText(h)}</span>
                  </li>
                ))}
              </ul>
            </section>
          </div>
        </div>
      </div>
    </div>
  );

  function evidenceText(action: string, level: string, e: Record<string, number | string>): string {
    const ev = c.autonomy.ev;
    if (level === "off") return ev.off;
    if (action === "flag_findings" && Number(e.flagged) === 0 && Number(e.decided) === 0 && Number(e.demo) > 0) return ev.flagDemo;
    const text = ev[action as keyof typeof ev];
    return text ? fill(text, e) : "";
  }

  function healthText(h: Health): string {
    const hc = c.health as Record<string, string>;
    const time = h.at ? formatRelative(h.at, lang) : "";
    if (h.key === "source" && h.state !== "off" && !h.at) return hc.source_none;
    if (h.key === "model" && h.state === "ok" && !h.at) return hc.model_ready;
    if (h.key === "backup" && h.state === "bad" && !h.at) return hc.backup_missing;
    if (h.key === "routines" && h.state === "bad" && !h.at) return hc.routines_silent;
    const text = hc[`${h.key}_${h.state}`];
    const line = text ? fill(text, { time }) : `${h.key} · ${h.state}`;
    // the routines' line also counts the runs that failed in the last 24 h, when there were any (plans/routines-design.md, 2026-12-18)
    return h.key === "routines" && h.state !== "off" && h.value ? `${line} · ${countText(c.routinesFailed, h.value, lang)}` : line;
  }
}
