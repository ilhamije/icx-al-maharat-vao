"use client";

import Link from "next/link";
import { useState } from "react";
import { MissionForm } from "@/components/MissionForm";
import { apiFetch } from "@/lib/api";
import type { ProposedAction } from "@/lib/chat";
import { actionDraft, afterDecision, afterRefusal, refusalOf, resultOf, shownState, type Refusal } from "@/lib/chatActions";
import { fill } from "@/lib/findings";
import { formatDateTime } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { MISSIONS_EVENT, fromLocalInput, toLocalInput, type MissionValues } from "@/lib/missions";

// Refusals after which the proposal can no longer be confirmed: an open form is closed and the card says why.
const FINAL: readonly Refusal[] = ["gone", "decided", "expired"];

// A mission or a reminder the chat prepared (plans/chat-actions-design.md, 2026-12-18), under the answer that prepared it. Nothing exists until
// the person taps Confirm. Edit opens the mission form (or a small reminder form) filled in, and saving it confirms with the values as they are
// then; the server checks them as POST /missions and POST /reminders do. A double tap gets 409 from the server and never makes two.
// The card's state lives with the chat's turns (onChange), so it stays right when the chat body is drawn again.
export function ActionCard({ action, onChange }: { action: ProposedAction; onChange: (a: ProposedAction) => void }) {
  const { t, lang } = useI18n();
  const c = t.ask.action;
  const s = action.summary;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Refusal | null>(null);
  const [formError, setFormError] = useState<string | null>(null); // the reminder form's own message, so a value can be fixed there
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(s.text ?? "");
  const [at, setAt] = useState(toLocalInput(s.due_at ?? null));
  const state = shownState(action);
  const result = resultOf(action.result_ref);
  const roomName = (d: string) => (t.office.rooms.list as Record<string, { name: string } | undefined>)[d]?.name ?? d;

  // Confirm (with the edits, when the person changed anything) or dismiss. The answer is why it was refused, or null when it worked.
  async function decide(step: "confirm" | "dismiss", edits?: MissionValues | { text: string; due_at: string | null }): Promise<Refusal | null> {
    setBusy(true);
    setError(null);
    try {
      const r = await apiFetch(`/chat/actions/${action.id}/${step}`, { method: "POST", ...(edits ? { body: JSON.stringify(edits) } : {}) });
      const body: unknown = await r.json().catch(() => null);
      if (r.ok) {
        onChange(afterDecision(action, step, body));
        if (step === "confirm") window.dispatchEvent(new Event(MISSIONS_EVENT)); // the board and "Needs you" read theirs again now
        return null;
      }
      const next = afterRefusal(action, r.status, body);
      if (next !== action) onChange(next);
      return refusalOf(r.status, body);
    } catch {
      return "failed";
    } finally {
      setBusy(false);
    }
  }

  // A lapsed proposal says so in its own line; repeating it as an error adds nothing.
  const show = (why: Refusal | null) => setError(why === "expired" ? null : why);

  // From an edit form: closed when it worked or can no longer work; otherwise it stays open with the message, so a value can be fixed.
  async function confirmEdited(edits: MissionValues | { text: string; due_at: string | null }): Promise<string | null> {
    const why = await decide("confirm", edits);
    if (why === null || FINAL.includes(why)) {
      setEditing(false);
      show(why);
      return null;
    }
    return c.errors[why];
  }

  function saveReminder(e: React.FormEvent) {
    e.preventDefault();
    // an untouched time is sent back as it was: the input has no seconds, and rounding is not a change the person made
    const due_at = s.due_at && at === toLocalInput(s.due_at) ? s.due_at : fromLocalInput(at);
    setFormError(null);
    void confirmEdited({ text: text.trim(), due_at }).then(setFormError);
  }

  // "Created M-12": the number in its own left-to-right run, so it reads the same in Arabic.
  const made = (template: string, no: string) => {
    const [pre, post = ""] = template.split("{no}");
    return <>{pre}<bdi dir="ltr">{no}</bdi>{post}</>;
  };

  return (
    <section className="ca-card" aria-label={c.label}>
      <span className="pill state-draft">{c.kind[action.kind]}</span>
      <strong dir="auto">{action.kind === "mission" ? s.title : s.text}</strong>
      <dl className="ca-fields">
        {action.kind === "mission" ? (
          <>
            {s.department && <><dt>{c.fields.department}</dt><dd>{roomName(s.department)}</dd></>}
            <dt>{c.fields.owner}</dt><dd>{s.owner || c.noOwner}</dd>
            {s.due_at && <><dt>{c.fields.due}</dt><dd>{formatDateTime(s.due_at, lang)}</dd></>}
            {s.reference && <><dt>{c.fields.reference}</dt><dd><bdi>{s.reference}</bdi></dd></>}
            {s.details && <><dt>{c.fields.details}</dt><dd dir="auto" className="ca-text">{s.details}</dd></>}
            {s.proof_needed && <><dt>{c.fields.proof}</dt><dd dir="auto">{s.proof_needed}</dd></>}
          </>
        ) : (
          s.due_at && <><dt>{c.fields.at}</dt><dd>{formatDateTime(s.due_at, lang)}</dd></>
        )}
      </dl>

      {state === "proposed" && error !== "gone" && !(editing && action.kind === "reminder") && (
        <>
          <p className="ca-note">{c.pending} {fill(c.until, { time: formatDateTime(action.expires_at, lang) })}</p>
          {/* the recorded decision (2026-12-16): a mission made from a conversation is not private, and the person is told before Confirm,
              not only in the Edit form (2026-12-18, after the review) */}
          {action.kind === "mission" && <p className="ca-note">{t.missions.form.fromChat}</p>}
          <div className="row">
            <button type="button" className="btn" disabled={busy} onClick={() => void decide("confirm").then(show)}>{busy ? c.working : c.confirm}</button>
            <button type="button" className="btn btn-quiet" disabled={busy} onClick={() => { setError(null); setFormError(null); setEditing(true); }}>{c.edit}</button>
            <button type="button" className="btn btn-quiet" disabled={busy} onClick={() => void decide("dismiss").then(show)}>{c.dismiss}</button>
          </div>
        </>
      )}

      {state === "proposed" && editing && action.kind === "reminder" && (
        <form className="ca-form" onSubmit={saveReminder} aria-label={c.reminderForm.title}>
          <label className="field">
            <span>{c.reminderForm.text}</span>
            <input required maxLength={300} value={text} dir="auto" onChange={(e) => setText(e.target.value)} />
          </label>
          <label className="field">
            <span>{c.reminderForm.at}</span>
            <input type="datetime-local" required value={at} onChange={(e) => setAt(e.target.value)} />
          </label>
          {formError && <p className="error" role="alert">{formError}</p>}
          <div className="row">
            <button type="submit" className="btn" disabled={busy || !text.trim() || !at}>{busy ? c.working : c.reminderForm.save}</button>
            <button type="button" className="btn btn-quiet" disabled={busy} onClick={() => { setEditing(false); setFormError(null); setText(s.text ?? ""); setAt(toLocalInput(s.due_at ?? null)); }}>
              {c.reminderForm.cancel}
            </button>
          </div>
        </form>
      )}

      {state === "proposed" && editing && action.kind === "mission" && (
        <MissionForm draft={actionDraft(action)} onClose={() => setEditing(false)} confirm={confirmEdited} />
      )}

      {state === "confirmed" && (
        <p className="ca-done" role="status">
          {made(action.kind === "reminder" ? c.createdReminder : c.createdMission, result?.no ?? "")}
          {" · "}
          <Link className="link" href={result?.href ?? "/missions"}>{c.open}</Link>
        </p>
      )}
      {state === "dismissed" && <p className="ca-note" role="status">{c.dismissed}</p>}
      {state === "expired" && <p className="ca-note" role="status">{c.expired}</p>}
      {state === "failed" && <p className="error" role="status">{c.failed}</p>}
      {error && <p className="error" role="alert">{c.errors[error]}</p>}
    </section>
  );
}
