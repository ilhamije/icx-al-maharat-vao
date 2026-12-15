"use client";

import { useEffect, useRef, useState } from "react";
import { apiFetch } from "@/lib/api";
import { useI18n } from "@/lib/i18n/provider";
import { TITLE_MAX, fromLocalInput, toLocalInput, type Board, type MissionDetail, type MissionDraft, type Person } from "@/lib/missions";
import { ROOMS } from "@/lib/officeRooms";

type Props = {
  mission?: MissionDetail; // given: change it; left out: a new one
  draft?: MissionDraft;
  people?: Person[]; // who may own it; read here when the caller does not have the list
  onClose: () => void;
  onSaved: (m: MissionDetail) => void;
};

// The one form for a mission: new, changed, or made from a chat answer or a finding (then it opens filled in, and the person decides what stays).
export function MissionForm({ mission, draft = {}, people: given, onClose, onSaved }: Props) {
  const { t } = useI18n();
  const m = t.missions;
  const ref = useRef<HTMLDialogElement>(null);
  const [title, setTitle] = useState(mission?.title ?? draft.title ?? "");
  const [department, setDepartment] = useState<string>(mission?.department ?? draft.department ?? "");
  const [owner, setOwner] = useState(mission?.owner?.id ?? "");
  const [due, setDue] = useState(toLocalInput(mission?.due_at ?? null));
  const [detail, setDetail] = useState(mission?.detail ?? draft.detail ?? "");
  const [reference, setReference] = useState(mission?.reference ?? draft.reference ?? "");
  const [evidence, setEvidence] = useState(mission?.evidence_needed ?? "");
  const [people, setPeople] = useState<Person[]>(given ?? []);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const fromFinding = mission ? mission.source === "finding" : draft.source === "finding"; // the reference is the finding's own

  useEffect(() => { ref.current?.showModal(); }, []);
  useEffect(() => {
    if (given) return;
    let live = true;
    apiFetch("/missions").then(async (r) => { if (r.ok && live) setPeople(((await r.json()) as Board).people); }).catch(() => undefined);
    return () => { live = false; };
  }, [given]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    e.stopPropagation();
    setBusy(true);
    setFailed(false);
    // an untouched due date is sent back as it was: the input has no seconds, and rounding is not a change the person made
    const due_at = mission && due === toLocalInput(mission.due_at) ? mission.due_at : fromLocalInput(due);
    const body = { title, department, owner_id: owner || null, due_at, detail, reference, evidence_needed: evidence };
    try {
      const r = mission
        ? await apiFetch(`/missions/${mission.id}`, { method: "PATCH", body: JSON.stringify(body) })
        : await apiFetch("/missions", { method: "POST", body: JSON.stringify({ ...body, source: draft.source ?? "manual", finding_id: draft.finding_id ?? null }) });
      if (!r.ok) throw new Error(String(r.status));
      onSaved((await r.json()) as MissionDetail);
      return;
    } catch {
      setFailed(true);
    }
    setBusy(false);
  }

  // an owner who can no longer own missions (left, or another role) stays in the list, so saving does not silently remove them
  const owners = mission?.owner && !people.some((p) => p.id === mission.owner!.id) ? [mission.owner, ...people] : people;

  return (
    <dialog ref={ref} className="dialog ms-dialog" onClose={onClose} onKeyDown={(e) => e.stopPropagation()} aria-labelledby="mission-form-title">
      <form onSubmit={submit}>
        <h2 id="mission-form-title">{mission ? m.form.editTitle : m.form.newTitle}</h2>
        {draft.source === "chat" && <p className="muted small">{m.form.fromChat}</p>}
        <label className="field">
          <span>{m.form.title}</span>
          <input required maxLength={TITLE_MAX} value={title} dir="auto" onChange={(e) => setTitle(e.target.value)} />
        </label>
        <div className="ms-two">
          <label className="field">
            <span>{m.form.department}</span>
            <select required value={department} onChange={(e) => setDepartment(e.target.value)}>
              <option value="" disabled>{m.form.pick}</option>
              {ROOMS.map((r) => <option key={r.id} value={r.id}>{t.office.rooms.list[r.id].name}</option>)}
            </select>
          </label>
          <label className="field">
            <span>{m.form.owner}</span>
            <select value={owner} onChange={(e) => setOwner(e.target.value)}>
              <option value="">{m.noOwner}</option>
              {owners.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </label>
          <label className="field">
            <span>{m.form.due}</span>
            <input type="datetime-local" value={due} onChange={(e) => setDue(e.target.value)} />
          </label>
          <label className="field">
            <span>{m.form.reference}</span>
            <input maxLength={200} value={reference} readOnly={fromFinding} dir="auto" placeholder={m.form.referenceHint} onChange={(e) => setReference(e.target.value)} />
          </label>
        </div>
        <label className="field">
          <span>{m.form.detail}</span>
          <textarea rows={4} maxLength={8000} value={detail} dir="auto" onChange={(e) => setDetail(e.target.value)} />
        </label>
        <label className="field">
          <span>{m.form.evidence}</span>
          <input maxLength={500} value={evidence} dir="auto" placeholder={m.form.evidenceHint} onChange={(e) => setEvidence(e.target.value)} />
        </label>
        {failed && <p className="error" role="alert">{m.saveFailed}</p>}
        <div className="dialog-actions">
          <button type="submit" className="btn" disabled={busy || !title.trim()}>{busy ? m.saving : mission ? m.form.save : m.form.create}</button>
          <button type="button" className="btn btn-quiet" onClick={() => ref.current?.close()}>{m.cancelButton}</button>
        </div>
      </form>
    </dialog>
  );
}
