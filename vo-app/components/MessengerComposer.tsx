"use client";

import { useId, useLayoutEffect, useRef, useState } from "react";
import { useI18n } from "@/lib/i18n/provider";
import { BODY_MAX, MessengerError, matchPeople, mentionAt, mentionsIn, type Person } from "@/lib/messenger";

// What was typed and not sent, per conversation and person, until the page is closed: opening another conversation does not lose it.
const drafts = new Map<string, string>();

type Props = { draftKey: string; members: Person[]; label: string; onSend: (body: string, mentions: string[]) => Promise<void> };

// The writing box. Enter sends and Shift + Enter makes a new line; on a touch screen Enter makes the new line and the button sends.
// "@" offers the people of the conversation.
export function Composer({ draftKey, members, label, onSend }: Props) {
  const { t } = useI18n();
  const m = t.messenger;
  const [text, setText] = useState(drafts.get(draftKey) ?? "");
  const [at, setAt] = useState<{ start: number; query: string } | null>(null);
  const [pick, setPick] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ref = useRef<HTMLTextAreaElement>(null);
  const caret = useRef<number | null>(null);
  const listId = useId();
  const people = at ? matchPeople(members, at.query).slice(0, 6) : [];
  const active = Math.min(pick, people.length - 1);

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight + 2}px`; // the stylesheet holds it at its most
    if (caret.current !== null) {
      el.setSelectionRange(caret.current, caret.current);
      caret.current = null;
    }
  }, [text]);

  function change(v: string, pos: number) {
    setText(v);
    if (v) drafts.set(draftKey, v);
    else drafts.delete(draftKey);
    setAt(mentionAt(v, pos));
    setPick(0);
  }

  function choose(p: Person) {
    if (!at || !ref.current) return;
    const end = at.start + 1 + at.query.length;
    const before = `${text.slice(0, at.start)}@${p.name} `;
    caret.current = before.length;
    change(before + text.slice(end), before.length);
    setAt(null);
    ref.current.focus();
  }

  async function send() {
    const body = text.trim();
    if (!body || busy) return;
    setBusy(true);
    setError(null);
    try {
      await onSend(body, mentionsIn(body, members));
      change("", 0);
    } catch (e) {
      setError(e instanceof MessengerError && e.code === "too_fast" ? m.tooFast : m.sendFailed);
    }
    setBusy(false);
    ref.current?.focus();
  }

  function onKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (e.nativeEvent.isComposing) return;
    if (people.length > 0) {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        setPick((active + (e.key === "ArrowDown" ? 1 : people.length - 1)) % people.length);
        return;
      }
      if (e.key === "Enter" || e.key === "Tab") { e.preventDefault(); choose(people[active]); return; }
      if (e.key === "Escape") { e.preventDefault(); setAt(null); return; }
    }
    if (e.key === "Enter" && !e.shiftKey && !window.matchMedia("(pointer: coarse)").matches) {
      e.preventDefault();
      void send();
    }
  }

  return (
    <form className="mg-form" onSubmit={(e) => { e.preventDefault(); void send(); }}>
      {people.length > 0 && (
        <ul className="mg-mentions" role="listbox" id={listId} aria-label={m.mentionList}>
          {people.map((p, i) => (
            <li key={p.id} id={`${listId}-${i}`} role="option" aria-selected={i === active} onPointerDown={(e) => { e.preventDefault(); choose(p); }} dir="auto">{p.name}</li>
          ))}
        </ul>
      )}
      {error && <p className="error" role="alert">{error}</p>}
      <div className="mg-write">
        <textarea ref={ref} rows={1} dir="auto" value={text} maxLength={BODY_MAX} placeholder={label} aria-label={label} title={m.sendHint} readOnly={busy}
          aria-autocomplete="list" aria-controls={people.length > 0 ? listId : undefined} aria-activedescendant={people.length > 0 ? `${listId}-${active}` : undefined}
          onChange={(e) => change(e.target.value, e.target.selectionStart)} onKeyDown={onKeyDown} onBlur={() => setAt(null)} />
        <button type="submit" className="btn" disabled={busy || !text.trim()}>{m.send}</button>
      </div>
    </form>
  );
}
