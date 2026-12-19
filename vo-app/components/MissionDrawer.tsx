"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { DecisionForm } from "@/components/DecisionForm";
import { Drawer } from "@/components/Drawer";
import { RecordNo } from "@/components/FillNodes";
import { MissionForm } from "@/components/MissionForm";
import { apiFetch } from "@/lib/api";
import { decisionNo, type Decision, type Log } from "@/lib/decisions";
import { useAuth } from "@/lib/auth";
import { fill } from "@/lib/findings";
import { formatDate, formatDateTime, formatRelative } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { STATUSES, fromLocalInput, isClosed, missionNo, moveNeeds, reopensRoutine, routineOf, type MissionDetail, type MissionEvent, type MissionStatus, type Person } from "@/lib/missions";
import { routineNo } from "@/lib/schedules";
import { canOpen } from "@/lib/screens";

type Props = {
  id: number;
  moveTo: MissionStatus | null; // a card dropped on Done: the form opens on that move, asking for its evidence
  people: Person[];
  canWork: boolean;
  onClose: () => void;
  onChanged: () => void; // the board must refresh
};

export function MissionDrawer({ id, moveTo, people, canWork, onClose, onChanged }: Props) {
  const { t, lang } = useI18n();
  const m = t.missions;
  const { me } = useAuth();
  const [x, setX] = useState<MissionDetail | null>(null);
  const [missing, setMissing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  const [to, setTo] = useState<MissionStatus | "">(moveTo ?? "");
  const [proof, setProof] = useState("");
  const [blockText, setBlockText] = useState<string | null>(null); // null = the box is closed
  const [note, setNote] = useState("");
  const [remindAt, setRemindAt] = useState<string | null>(null);
  const [reminded, setReminded] = useState(false);
  const [decisions, setDecisions] = useState<Decision[] | null>(null); // the decisions about this mission (the decision log, 2026-12-19)
  const [deciding, setDeciding] = useState(false);

  const load = useCallback(async () => {
    try {
      const r = await apiFetch(`/missions/${id}`);
      if (!r.ok) throw new Error(String(r.status));
      setX((await r.json()) as MissionDetail);
    } catch {
      setMissing(true);
    }
  }, [id]);
  useEffect(() => { void load(); }, [load]);
  const loadDecisions = useCallback(async () => {
    try {
      const r = await apiFetch(`/decisions?mission_id=${id}`);
      if (r.ok) setDecisions(((await r.json()) as Log).items);
    } catch {
      // the section stays hidden: the mission itself is what the drawer is for
    }
  }, [id]);
  useEffect(() => { void loadDecisions(); }, [loadDecisions]);
  useEffect(() => { if (moveTo) setTo(moveTo); }, [moveTo]);

  async function send(path: string, body: unknown): Promise<boolean> {
    setBusy(true);
    setError(null);
    try {
      const r = await apiFetch(`/missions/${id}/${path}`, { method: "POST", body: JSON.stringify(body) });
      if (r.status === 409) {
        const reopen = path === "move" && x !== null && reopensRoutine(x, (body as { to_status: MissionStatus }).to_status);
        setError(reopen ? m.reopenConflict : m.conflict);
        await load();
        onChanged();
        return false;
      }
      if (!r.ok) throw new Error(String(r.status));
      setX((await r.json()) as MissionDetail);
      onChanged();
      return true;
    } catch {
      setError(m.saveFailed);
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function remind() {
    const due_at = fromLocalInput(remindAt ?? "");
    if (!due_at || !x) return;
    setBusy(true);
    setError(null);
    try {
      const r = await apiFetch("/reminders", { method: "POST", body: JSON.stringify({ text: x.title, due_at, mission_id: x.id }) });
      if (!r.ok) throw new Error(String(r.status));
      setRemindAt(null);
      setReminded(true);
      onChanged();
    } catch {
      setError(m.saveFailed);
    }
    setBusy(false);
  }

  const head = missionNo(id);
  if (!x) return <Drawer title={head} onClose={onClose}>{missing ? <p className="error" role="alert">{m.notFound}</p> : <p className="muted">{t.shell.loading}</p>}</Drawer>;

  const need = to ? moveNeeds(to) : null;
  const closed = isClosed(x.status);
  // a mission a routine opened (the collections follow-up): its routine's number, a link to that routine's run history for those who may see
  // the routines (management, the ICX admin)
  const routine = routineOf(x);
  const routineLink = routine !== null && (me?.capabilities.includes("manage_routines") ?? false);
  const what = (e: MissionEvent): string => {
    if (e.kind === "moved" && e.from_status && e.to_status) return fill(m.trail.moved, { from: m.status[e.from_status], to: m.status[e.to_status] });
    if (e.kind === "edited") return fill(m.trail.edited, { fields: (e.text ?? "").split(",").map((f) => (m.fields as Record<string, string>)[f] ?? f).join(lang === "ar" ? "، " : ", ") });
    return (m.trail as Record<string, string>)[e.kind] ?? e.kind;
  };

  return (
    <Drawer title={head} onClose={onClose}>
      <div className="ms-detail">
        <div className="row">
          <span className="pill sev-low">{m.status[x.status]}</span>
          {x.clock !== "none" && x.clock !== "ok" && <span className={`pill ${x.clock === "half" ? "sev-medium" : "sev-high"}`}>{m.clock[x.clock]}</span>}
          {x.blocked_reason && <span className="pill sev-high">{m.blocked}</span>}
        </div>
        <h3 dir="auto">{x.title}</h3>
        {x.blocked_reason && <p className="ms-blocked"><strong>{m.blocked}:</strong> <span dir="auto">{x.blocked_reason}</span></p>}
        {x.detail && <p className="ms-text" dir="auto">{x.detail}</p>}
        <dl className="facts">
          <div><dt>{m.form.department}</dt><dd>{(t.office.rooms.list as Record<string, { name: string } | undefined>)[x.department]?.name ?? x.department}</dd></div>
          <div><dt>{m.form.owner}</dt><dd>{x.owner?.name ?? m.noOwner}</dd></div>
          <div><dt>{m.due}</dt><dd>{x.due_at ? formatDateTime(x.due_at, lang) : m.noDue}</dd></div>
          <div>
            <dt>{m.sourceLabel}</dt>
            <dd>
              {m.source[x.source] ?? x.source}
              {x.source === "message" && (x.message
                ? <> · <Link className="link" href={`/messenger?c=${x.message.conversation_id}`}>{m.openMessage}</Link></>
                : <span className="muted small"> · {m.messageGone}</span>)}
              {routine !== null && <> · {routineLink ? <Link className="link" href={`/reports/routines?r=${routine}`}><RecordNo text={routineNo(routine)} /></Link> : <RecordNo text={routineNo(routine)} />}</>}
            </dd>
          </div>
          {x.reference && (
            <div>
              <dt>{m.form.reference}</dt>
              <dd><bdi>{x.finding_id && canOpen(me?.capabilities ?? [], "/alerts") ? <Link className="link" href={`/alerts?f=${x.finding_id}`}>{x.reference}</Link> : x.reference}</bdi></dd>
            </div>
          )}
          {x.evidence_needed && <div><dt>{m.form.evidence}</dt><dd dir="auto">{x.evidence_needed}</dd></div>}
          {x.evidence && <div><dt>{m.evidence}</dt><dd className="ms-text" dir="auto">{x.evidence}</dd></div>}
        </dl>

        {x.source === "routine" && <p className="muted small">{m.routineNote}</p>}
        {error && <p className="error" role="alert">{error}</p>}

        {canWork && (
          <form
            className="ms-move"
            onSubmit={(e) => {
              e.preventDefault();
              if (!to) return;
              void send("move", { from_status: x.status, to_status: to, ...(need ? { [need]: proof } : {}) }).then((ok) => { if (ok) { setTo(""); setProof(""); } });
            }}
          >
            <label className="field">
              <span>{m.moveTo}</span>
              <select value={to} onChange={(e) => setTo(e.target.value as MissionStatus)}>
                <option value="" disabled>{m.form.pick}</option>
                {STATUSES.filter((s) => s !== x.status).map((s) => <option key={s} value={s}>{m.status[s]}</option>)}
              </select>
            </label>
            {need && (
              <label className="field">
                <span>{need === "evidence" ? m.evidenceAsk : m.reasonAsk}</span>
                <textarea rows={3} required autoFocus maxLength={need === "evidence" ? 4000 : 500} value={proof} dir="auto" onChange={(e) => setProof(e.target.value)} />
              </label>
            )}
            <div className="row">
              <button type="submit" className="btn" disabled={busy || !to || (need !== null && !proof.trim())}>{m.move}</button>
              {!closed && <button type="button" className="btn btn-quiet" onClick={() => setEditing(true)}>{m.edit}</button>}
              {!closed && (x.blocked_reason
                ? <button type="button" className="btn btn-quiet" disabled={busy} onClick={() => void send("block", { reason: null })}>{m.unblock}</button>
                : <button type="button" className="btn btn-quiet" aria-expanded={blockText !== null} onClick={() => setBlockText((b) => (b === null ? "" : null))}>{m.block}</button>)}
            </div>
          </form>
        )}
        {blockText !== null && !x.blocked_reason && !closed && (
          <form onSubmit={(e) => { e.preventDefault(); void send("block", { reason: blockText }).then((ok) => { if (ok) setBlockText(null); }); }}>
            <label className="field"><span>{m.blockAsk}</span><input required autoFocus maxLength={500} value={blockText} dir="auto" onChange={(e) => setBlockText(e.target.value)} /></label>
            <button type="submit" className="btn" disabled={busy || !blockText.trim()}>{m.blockSave}</button>
          </form>
        )}

        <div>
          {remindAt === null ? (
            <div className="row">
              <button type="button" className="btn btn-quiet" onClick={() => { setRemindAt(""); setReminded(false); }}>{m.remind}</button>
              {reminded && <span role="status" className="small">{m.reminded}</span>}
            </div>
          ) : (
            <form onSubmit={(e) => { e.preventDefault(); void remind(); }}>
              <label className="field"><span>{m.remindAt}</span><input type="datetime-local" required autoFocus value={remindAt} onChange={(e) => setRemindAt(e.target.value)} /></label>
              <div className="row">
                <button type="submit" className="btn" disabled={busy || !remindAt}>{m.remindSave}</button>
                <button type="button" className="btn btn-quiet" onClick={() => setRemindAt(null)}>{m.cancelButton}</button>
              </div>
            </form>
          )}
        </div>

        {decisions !== null && (
          <section aria-labelledby="ms-decisions-title" className="ms-decisions">
            <h3 id="ms-decisions-title">{t.decisions.mission.title}</h3>
            {decisions.length === 0 ? <p className="muted small">{t.decisions.mission.none}</p> : (
              <ul>
                {decisions.map((d) => (
                  <li key={d.id} data-withdrawn={d.withdrawn ? "true" : undefined}>
                    <Link className="link num" href="/decisions" dir="ltr">{decisionNo(d.id)}</Link>{" "}
                    <span dir="auto">{d.text}</span>
                    <small className="muted"> · {d.decided_by.name} · <bdi dir="ltr">{formatDate(d.decided_on, lang, "UTC")}</bdi>
                      {d.standing && <> · {t.decisions.standing}</>}{d.withdrawn && <> · {t.decisions.withdrawn}</>}</small>
                  </li>
                ))}
              </ul>
            )}
            {canWork && <button type="button" className="btn btn-quiet" onClick={() => setDeciding(true)}>{t.decisions.mission.record}</button>}
          </section>
        )}

        <section aria-labelledby="ms-trail-title">
          <h3 id="ms-trail-title">{m.trailTitle}</h3>
          {canWork && (
            <form className="ms-note" onSubmit={(e) => { e.preventDefault(); void send("notes", { text: note }).then((ok) => { if (ok) setNote(""); }); }}>
              <label className="field"><span className="sr-only">{m.noteLabel}</span><textarea rows={2} maxLength={4000} value={note} dir="auto" placeholder={m.noteLabel} onChange={(e) => setNote(e.target.value)} /></label>
              <button type="submit" className="btn btn-quiet" disabled={busy || !note.trim()}>{m.noteSave}</button>
            </form>
          )}
          <ul className="of-history">
            {[...x.events].reverse().map((e, i) => (
              <li key={x.events.length - i}>
                <span><strong>{e.by}</strong> · {what(e)}</span>
                {e.text && e.kind !== "edited" && <span className="ms-text" dir="auto">{e.text}</span>}
                <small className="muted" title={formatDateTime(e.at, lang)}>{formatRelative(e.at, lang)}</small>
              </li>
            ))}
          </ul>
        </section>
      </div>
      {deciding && <DecisionForm draft={{ mission_id: x.id }} missionTitle={x.title} onClose={() => setDeciding(false)} onSaved={() => { setDeciding(false); void loadDecisions(); }} />}
      {editing && <MissionForm mission={x} people={people} onClose={() => setEditing(false)} onSaved={(d) => { setX(d); setEditing(false); onChanged(); }} />}
    </Drawer>
  );
}
