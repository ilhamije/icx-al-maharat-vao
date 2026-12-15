"use client";

import { useState } from "react";
import { apiFetch } from "@/lib/api";
import { formatDateTime, formatRelative } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { fromLocalInput, missionNo, type Reminder } from "@/lib/missions";

// A person's own reminders (nobody else sees them). Shown in the app when due; nothing is sent, and the panel says so.
export function Reminders({ items, onChanged, onOpenMission }: { items: Reminder[]; onChanged: () => void; onOpenMission: (id: number) => void }) {
  const { t, lang } = useI18n();
  const m = t.missions;
  const [text, setText] = useState("");
  const [at, setAt] = useState("");
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);

  async function post(path: string, body?: unknown): Promise<boolean> {
    setBusy(true);
    setFailed(false);
    try {
      const r = await apiFetch(path, { method: "POST", ...(body ? { body: JSON.stringify(body) } : {}) });
      if (!r.ok) throw new Error(String(r.status));
      onChanged();
      return true;
    } catch {
      setFailed(true);
      return false;
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card ms-reminders" aria-labelledby="ms-rem-title">
      <h2 id="ms-rem-title">{m.remindersTitle}</h2>
      <p className="muted small">{m.remindersNote}</p>
      <form className="ms-rem-form" onSubmit={(e) => { e.preventDefault(); void post("/reminders", { text, due_at: fromLocalInput(at) }).then((ok) => { if (ok) { setText(""); setAt(""); } }); }}>
        <label className="field"><span>{m.reminderText}</span><input required maxLength={300} value={text} dir="auto" onChange={(e) => setText(e.target.value)} /></label>
        <label className="field"><span>{m.remindAt}</span><input type="datetime-local" required value={at} onChange={(e) => setAt(e.target.value)} /></label>
        <button type="submit" className="btn" disabled={busy || !text.trim() || !at}>{m.reminderAdd}</button>
      </form>
      {failed && <p className="error" role="alert">{m.saveFailed}</p>}
      {items.length === 0 ? <p className="muted">{m.remindersEmpty}</p> : (
        <ul className="of-history">
          {items.map((r) => (
            <li key={r.id} className="ms-rem">
              <span className="ms-rem-text">
                <span dir="auto">{r.text}</span>
                <small className={r.due ? "ms-late" : "muted"} title={formatDateTime(r.due_at, lang)}>
                  {formatRelative(r.due_at, lang)}
                  {r.mission_id !== null && <> · <button type="button" className="link ms-linkbtn" onClick={() => onOpenMission(r.mission_id!)}><bdi dir="ltr">{missionNo(r.mission_id)}</bdi></button></>}
                </small>
              </span>
              <button type="button" className="btn btn-quiet" disabled={busy} onClick={() => void post(`/reminders/${r.id}/done`)} aria-label={`${m.reminderDone}: ${r.text}`}>{m.reminderDone}</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
