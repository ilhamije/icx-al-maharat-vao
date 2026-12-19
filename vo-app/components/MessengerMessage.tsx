"use client";

import Link from "next/link";
import { useState } from "react";
import { DecisionForm } from "@/components/DecisionForm";
import { MissionForm } from "@/components/MissionForm";
import { apiFetch } from "@/lib/api";
import { decisionDraftOf, decisionNo } from "@/lib/decisions";
import { useAuth } from "@/lib/auth";
import { fill } from "@/lib/findings";
import { formatDateTime } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { BODY_MAX, call, mentionsIn, messageTitle, missionDraftOf, segments, timeOf, tomorrowAtNine, writtenAt, type Member, type Message } from "@/lib/messenger";
import { fromLocalInput, missionNo } from "@/lib/missions";
import { countText } from "@/lib/plural";

type Props = {
  message: Message;
  me: string;
  members: Member[];
  archived: boolean;
  compact?: boolean; // right after another one of the same person: no name again
  hasNewReplies?: boolean;
  onThread?: () => void; // left out inside a thread
  onChanged: () => void;
};

export function MessageText({ message }: { message: Message }) {
  return (
    <p className="mg-text" dir="auto">
      {segments(message.body, message.mentions).map((s, i) =>
        s.kind === "link" ? <a key={i} className="link" href={s.text} target="_blank" rel="noopener noreferrer nofollow" dir="ltr">{s.text}</a>
        : s.kind === "mention" ? <b key={i} className="mg-mention">{s.text}</b>
        : <span key={i}>{s.text}</span>)}
    </p>
  );
}

// One message with what can be done to it: reply and pin for everyone in the conversation, edit and delete for its writer, and turning it into
// work (SOW S12, R17, 2026-12-19): a mission for those who work missions, a private reminder for those who see them. Nothing is made until
// the person saves; a mission links back to the message, which only the conversation's members can open.
export function MessageItem({ message: x, me, members, archived, compact, hasNewReplies, onThread, onChanged }: Props) {
  const { t, lang } = useI18n();
  const m = t.messenger;
  const { me: who } = useAuth();
  const caps = who?.capabilities ?? [];
  const canWork = caps.includes("work_missions");
  const canRemind = caps.includes("view_missions");
  const [mode, setMode] = useState<"read" | "edit" | "remove" | "remind">("read");
  const [making, setMaking] = useState(false);
  const [made, setMade] = useState<number | null>(null);
  const [deciding, setDeciding] = useState(false);
  const [decided, setDecided] = useState<number | null>(null);
  const [remText, setRemText] = useState("");
  const [remWhen, setRemWhen] = useState("");
  const [reminded, setReminded] = useState<string | null>(null);
  const [open, setOpen] = useState(false); // the actions on a touch screen, which has no hover
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const mine = x.author.id === me;

  async function act(path: string, method: "POST" | "PATCH" | "DELETE", body?: unknown) {
    setBusy(true);
    setFailed(false);
    try {
      await call(`/messages/${x.id}${path}`, method, body);
      setMode("read");
      setOpen(false);
      onChanged();
    } catch {
      setFailed(true);
    }
    setBusy(false);
  }

  async function remind(e: React.FormEvent) {
    e.preventDefault();
    const due_at = fromLocalInput(remWhen);
    if (!due_at) return;
    setBusy(true);
    setFailed(false);
    try {
      const r = await apiFetch("/reminders", { method: "POST", body: JSON.stringify({ text: remText.trim(), due_at }) });
      if (!r.ok) throw new Error(String(r.status));
      setReminded(due_at);
      setMode("read");
    } catch {
      setFailed(true);
    }
    setBusy(false);
  }

  const named = x.mentions.some((p) => p.id === me);
  return (
    <article className="mg-msg" data-compact={compact ? "true" : undefined} data-named={named ? "true" : undefined} data-actions={open ? "true" : undefined}>
      {!compact && (
        <header>
          <i aria-hidden="true" data-mine={mine ? "true" : undefined}>{x.author.name.trim().charAt(0)}</i>
          <b dir="auto">{mine ? m.you : x.author.name}</b>
          <time className="num" dateTime={x.created_at} title={formatDateTime(x.created_at, lang)}>{timeOf(x.created_at)}</time>
          {x.pinned && <span className="pill sev-low">{m.pinned}</span>}
        </header>
      )}
      {x.deleted ? <p className="mg-text muted"><em>{m.deleted}</em></p> : mode === "edit" ? (
        <form className="mg-edit" onSubmit={(e) => { e.preventDefault(); void act("", "PATCH", { body: text, mentions: mentionsIn(text, members) }); }}>
          <textarea autoFocus rows={3} dir="auto" maxLength={BODY_MAX} value={text} aria-label={m.edit} onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); setMode("read"); } }} />
          <div className="row">
            <button type="submit" className="btn" disabled={busy || !text.trim()}>{m.save}</button>
            <button type="button" className="btn btn-quiet" onClick={() => setMode("read")}>{m.cancel}</button>
          </div>
        </form>
      ) : (
        <MessageText message={x} />
      )}
      {mode === "remind" && (
        <form className="mg-edit mg-remind" onSubmit={(e) => void remind(e)}>
          <label className="field"><span>{m.remind.text}</span>
            <input autoFocus dir="auto" maxLength={300} value={remText} onChange={(e) => setRemText(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); setMode("read"); } }} />
          </label>
          <label className="field"><span>{m.remind.when}</span>
            <input type="datetime-local" value={remWhen} onChange={(e) => setRemWhen(e.target.value)} required />
          </label>
          <div className="row">
            <button type="submit" className="btn" disabled={busy || !remText.trim() || !remWhen}>{m.remind.save}</button>
            <button type="button" className="btn btn-quiet" onClick={() => setMode("read")}>{m.cancel}</button>
          </div>
        </form>
      )}
      {made !== null && <p role="status" className="small mg-made">{m.missionMade} <Link className="link" href={`/missions?m=${made}`}><bdi dir="ltr">{missionNo(made)}</bdi></Link></p>}
      {decided !== null && <p role="status" className="small mg-made">{m.decisionMade} <Link className="link" href="/decisions"><bdi dir="ltr">{decisionNo(decided)}</bdi></Link></p>}
      {deciding && <DecisionForm draft={decisionDraftOf(x)} onClose={() => setDeciding(false)} onSaved={(saved) => { setDecided(saved.id); setDeciding(false); }} />}
      {reminded && <p role="status" className="small mg-made">{fill(m.remind.made, { when: formatDateTime(reminded, lang) })} <Link className="link" href="/missions">{m.remind.where}</Link></p>}
      {making && (
        <MissionForm draft={missionDraftOf(x, m.fromLine, writtenAt(x.created_at, lang))} onClose={() => setMaking(false)}
          onSaved={(saved) => { setMade(saved.id); setMaking(false); }} />
      )}
      {compact && x.pinned && <span className="pill sev-low">{m.pinned}</span>}
      {x.edited && !x.deleted && <small className="muted">({m.edited})</small>}
      {failed && <p className="error" role="alert">{m.actionFailed}</p>}
      {mode === "remove" && (
        <div className="row mg-ask" role="alertdialog" aria-label={m.removeAsk}>
          <b>{m.removeAsk}</b>
          <button type="button" className="btn btn-danger" disabled={busy} onClick={() => void act("", "DELETE")}>{m.removeYes}</button>
          <button type="button" className="btn btn-quiet" autoFocus onClick={() => setMode("read")}>{m.cancel}</button>
        </div>
      )}
      {onThread && x.replies > 0 && (
        <button type="button" className="mg-replies" onClick={onThread}>
          {countText(m.replies, x.replies, lang)}{hasNewReplies && <span className="pill sev-medium">{m.newReplies}</span>}
        </button>
      )}
      {mode === "read" && !x.deleted && (
        <>
          <button type="button" className="mg-more" aria-expanded={open} aria-label={m.actions} onClick={() => setOpen(!open)}>⋯</button>
          <div className="mg-actions" role="group" aria-label={m.actions}>
            {onThread && !archived && <button type="button" onClick={() => { setOpen(false); onThread(); }}>{m.reply}</button>}
            <button type="button" disabled={busy} onClick={() => void act("/pin", x.pinned ? "DELETE" : "POST")}>{x.pinned ? m.unpin : m.pin}</button>
            {mine && !archived && <button type="button" onClick={() => { setText(x.body); setMode("edit"); }}>{m.edit}</button>}
            {mine && <button type="button" onClick={() => setMode("remove")}>{m.remove}</button>}
            {canWork && <button type="button" onClick={() => { setOpen(false); setMaking(true); }}>{m.toMission}</button>}
            {canWork && <button type="button" onClick={() => { setOpen(false); setDeciding(true); }}>{m.toDecision}</button>}
            {canRemind && (
              <button type="button" onClick={() => { setOpen(false); setRemText(messageTitle(x.body)); setRemWhen(tomorrowAtNine()); setMode("remind"); }}>{m.remindMe}</button>
            )}
          </div>
        </>
      )}
    </article>
  );
}
