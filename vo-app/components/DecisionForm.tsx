"use client";

import { useEffect, useRef, useState } from "react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { CONTEXT_MAX, DECISIONS_EVENT, TEXT_MAX, type Decision, type DecisionDraft, type Log, type Person } from "@/lib/decisions";
import { useI18n } from "@/lib/i18n/provider";
import { missionNo } from "@/lib/missions";

type Props = {
  draft?: DecisionDraft;
  missionTitle?: string; // the mission it is about, shown by name (the drawer knows it)
  people?: Person[]; // who may be named as the one who decided; read here when the caller does not have the list
  today?: string; // the office's day (YYYY-MM-DD): the latest date allowed
  onClose: () => void;
  onSaved?: (d: Decision) => void;
};

// Record a decision (the decision log, SOW S06): new, or filled in from a messenger message or a mission. Never changed after: a decision
// that no longer holds is withdrawn with a reason (on the log), so what was decided stays readable.
export function DecisionForm({ draft = {}, missionTitle, people: given, today: givenToday, onClose, onSaved }: Props) {
  const { t } = useI18n();
  const d = t.decisions;
  const { me } = useAuth();
  const ref = useRef<HTMLDialogElement>(null);
  const [text, setText] = useState(draft.text ?? "");
  const [by, setBy] = useState(draft.decided_by ?? me?.id ?? "");
  const [on, setOn] = useState(draft.decided_on ?? givenToday ?? "");
  const [standing, setStanding] = useState(false);
  const [context, setContext] = useState(draft.context ?? "");
  const [people, setPeople] = useState<Person[]>(given ?? []);
  const [today, setToday] = useState(givenToday ?? "");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);

  useEffect(() => { ref.current?.showModal(); }, []);
  useEffect(() => {
    if (given && givenToday) return;
    let live = true;
    // no mission has id 0: the log answers its people and its day without the decisions
    apiFetch("/decisions?mission_id=0").then(async (r) => {
      if (!r.ok || !live) return;
      const log = (await r.json()) as Log;
      setPeople(log.people);
      setToday(log.today);
      setOn((v) => v || log.today);
    }).catch(() => undefined);
    return () => { live = false; };
  }, [given, givenToday]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    e.stopPropagation();
    setBusy(true);
    setFailed(null);
    const body = { text, decided_by: by || null, decided_on: on || null, standing, context: context.trim() || null, mission_id: draft.mission_id ?? null, message_id: draft.message_id ?? null };
    try {
      const r = await apiFetch("/decisions", { method: "POST", body: JSON.stringify(body) });
      if (!r.ok) throw new Error(String(r.status));
      const saved = (await r.json()) as Decision;
      window.dispatchEvent(new Event(DECISIONS_EVENT));
      onSaved?.(saved);
      return;
    } catch {
      setFailed(d.form.saveFailed);
    }
    setBusy(false);
  }

  // the one who decided may not be in the list (the author of a message who has left): then the field falls back to the person recording it
  const known = people.length === 0 || people.some((p) => p.id === by);

  return (
    <dialog ref={ref} className="dialog ms-dialog" onClose={onClose} onKeyDown={(e) => e.stopPropagation()} aria-labelledby="decision-form-title">
      <form onSubmit={submit}>
        <h2 id="decision-form-title">{d.form.title}</h2>
        <p className="muted small">{d.form.never}</p>
        {draft.message_id !== undefined && <p className="muted small">{d.form.fromMessage}</p>}
        {draft.mission_id !== undefined && (
          <p className="small">{d.form.about} <bdi dir="ltr" className="num">{missionNo(draft.mission_id)}</bdi>{missionTitle && <> · <bdi>{missionTitle}</bdi></>}</p>
        )}
        <label className="field">
          <span>{d.form.text}</span>
          <textarea required rows={3} maxLength={TEXT_MAX} value={text} dir="auto" placeholder={d.form.textHint} onChange={(e) => setText(e.target.value)} />
        </label>
        <div className="ms-two">
          <label className="field">
            <span>{d.form.by}</span>
            <select value={known ? by : me?.id ?? ""} onChange={(e) => setBy(e.target.value)}>
              {people.length === 0 && me && <option value={me.id}>{me.full_name}</option>}
              {people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </label>
          <label className="field">
            <span>{d.form.on}</span>
            <input type="date" required value={on} max={today || undefined} onChange={(e) => setOn(e.target.value)} />
          </label>
        </div>
        <label className="field">
          <span>{d.form.context}</span>
          <input maxLength={CONTEXT_MAX} value={context} dir="auto" placeholder={d.form.contextHint} onChange={(e) => setContext(e.target.value)} />
        </label>
        <label className="check">
          <input type="checkbox" checked={standing} onChange={(e) => setStanding(e.target.checked)} />
          <span>{d.form.standing}<small className="muted"> {d.form.standingHint}</small></span>
        </label>
        {failed && <p className="error" role="alert">{failed}</p>}
        <div className="dialog-actions">
          <button type="submit" className="btn" disabled={busy || !text.trim() || !on}>{busy ? d.saving : d.form.save}</button>
          <button type="button" className="btn btn-quiet" onClick={() => ref.current?.close()}>{d.cancel}</button>
        </div>
      </form>
    </dialog>
  );
}
