"use client";

import { useState } from "react";
import { formatDateTime } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { BODY_MAX, call, mentionsIn, segments, timeOf, type Member, type Message } from "@/lib/messenger";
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

// One message with what can be done to it: reply and pin for everyone in the conversation, edit and delete for its writer.
export function MessageItem({ message: x, me, members, archived, compact, hasNewReplies, onThread, onChanged }: Props) {
  const { t, lang } = useI18n();
  const m = t.messenger;
  const [mode, setMode] = useState<"read" | "edit" | "remove">("read");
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
          </div>
        </>
      )}
    </article>
  );
}
