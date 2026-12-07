"use client";

import { useEffect, useReducer, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ChatAnswer } from "@/components/ChatAnswer";
import { sessionLabel } from "@/lib/chat";
import { useChatDockSlot } from "@/lib/chatDock";
import { escape, INITIAL, reduce, trapsFocus } from "@/lib/chatWidget";
import { fill } from "@/lib/findings";
import { useI18n } from "@/lib/i18n/provider";
import { useCurrentPageContext } from "@/lib/pageContext";
import { useChat } from "@/lib/useChat";

const FOCUSABLE = 'button:not([disabled]), [href], input:not([disabled]), select, textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

// The floating "Ask the Accountant" chat. Mounted once in the shell, so it stays open (and keeps its conversation) while people move between pages.
export function ChatWidget() {
  const { t } = useI18n();
  const w = t.chatWidget;
  const chat = useChat();
  const pageContext = useCurrentPageContext();
  const available = chat.available === true;
  const [s, dispatch] = useReducer((st: typeof INITIAL, a: Parameters<typeof reduce>[1]) => reduce(st, a, available), INITIAL);
  const [text, setText] = useState("");
  const [dismissed, setDismissed] = useState<string | null>(null); // the context id whose chip the person removed
  const [confirming, setConfirming] = useState(false);
  const launcher = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const wasOpen = useRef(false);

  const context = pageContext && pageContext.id !== dismissed ? pageContext : null;
  const isOpen = s.view === "open";
  const slot = useChatDockSlot(); // a page may offer a place for the chat (the Dashboard)
  const dockedHere = s.docked && !!slot; // docked, and this page has the place: the panel is drawn there

  // Focus: the input when the panel opens, the round button when it closes or is tucked away.
  useEffect(() => {
    if (isOpen && !s.history) input.current?.focus();
    if (!isOpen && wasOpen.current) launcher.current?.focus();
    wasOpen.current = isOpen;
  }, [isOpen, s.history, dockedHere]);

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: "end" });
  }, [chat.turns, chat.busy, isOpen]);

  function onKeyDown(e: React.KeyboardEvent) {
    if (e.key === "Escape") {
      const a = escape(s);
      if (a) {
        e.stopPropagation();
        dispatch(a);
      }
      return;
    }
    if (e.key === "Tab" && trapsFocus(s) && panel.current) {
      const items = [...panel.current.querySelectorAll<HTMLElement>(FOCUSABLE)].filter((el) => el.offsetParent !== null);
      if (items.length === 0) return;
      const first = items[0];
      const last = items[items.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    }
  }

  function submit(message: string) {
    const q = message.trim();
    if (!q || chat.busy || !available) return;
    setText("");
    void chat.send(q, context);
  }

  const label = t.ask.title;
  const chatClass = `chat-panel${s.expanded ? " chat-expanded" : ""}${dockedHere ? " chat-docked" : ""}`;

  const panelEl = s.view !== "closed" ? (
        <div
          ref={panel}
          className={chatClass}
          role="dialog"
          aria-label={label}
          aria-modal={s.expanded ? true : undefined}
          data-view={s.view}
        >
          <header className="chat-head">
            <h2>{label}</h2>
            <div className="chat-tools">
              {s.view === "open" && (
                <>
                  <button type="button" className="chat-icon-btn" onClick={() => { void chat.open(""); setConfirming(false); }} disabled={chat.busy} aria-label={t.ask.newChat} title={t.ask.newChat}>＋</button>
                  <button type="button" className="chat-icon-btn" onClick={() => dispatch({ type: "toggleHistory" })} aria-pressed={s.history} aria-label={w.history} title={w.history}>☰</button>
                  {dockedHere ? (
                    <button type="button" className="chat-icon-btn" onClick={() => dispatch({ type: "toggleDock" })} aria-label={w.undock} title={w.undock}>⇲</button>
                  ) : (
                    <>
                      {slot && <button type="button" className="chat-icon-btn" onClick={() => dispatch({ type: "toggleDock" })} aria-label={w.dock} title={w.dock}>⇱</button>}
                      <button type="button" className="chat-icon-btn chat-expand-btn" onClick={() => dispatch({ type: "toggleExpand" })} aria-pressed={s.expanded} aria-label={s.expanded ? w.shrink : w.expand} title={s.expanded ? w.shrink : w.expand}>⤢</button>
                    </>
                  )}
                </>
              )}
              {dockedHere ? null : s.view === "open" ? (
                <button type="button" className="chat-icon-btn" onClick={() => dispatch({ type: "minimize" })} aria-label={w.minimize} title={w.minimize}>–</button>
              ) : (
                <button type="button" className="chat-icon-btn" onClick={() => dispatch({ type: "launcher" })} aria-label={w.restore} title={w.restore}>▴</button>
              )}
              <button type="button" className="chat-icon-btn" onClick={() => dispatch({ type: "close" })} aria-label={w.close} title={w.close}>×</button>
            </div>
          </header>

          {s.view === "open" && (
            <>
              {s.history ? (
                <div className="chat-body" aria-label={w.history}>
                  <h3 className="chat-sub">{w.history}</h3>
                  {chat.sessions.length === 0 ? (
                    <p className="muted">{w.noHistory}</p>
                  ) : (
                    <ul className="chat-sessions">
                      {chat.sessions.map((x) => (
                        <li key={x.id}>
                          <button type="button" className="chat-session" aria-current={x.id === chat.active ? "true" : undefined} onClick={() => { void chat.open(x.id).then(() => dispatch({ type: "closeHistory" })); }}>
                            {sessionLabel(x, t.ask.untitled)}
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                  {chat.active && !confirming && (
                    <button type="button" className="btn btn-quiet" disabled={chat.busy} onClick={() => setConfirming(true)}>{t.ask.deleteChat}</button>
                  )}
                  {confirming && (
                    <div role="alertdialog" aria-label={t.ask.deleteChat}>
                      <p>{t.ask.deleteConfirm}</p>
                      <div className="row">
                        <button type="button" className="btn" onClick={() => { void chat.remove(); setConfirming(false); }}>{t.ask.deleteYes}</button>
                        <button type="button" className="btn btn-quiet" onClick={() => setConfirming(false)}>{t.ask.deleteNo}</button>
                      </div>
                    </div>
                  )}
                  <p className="muted small">{fill(t.ask.private, { days: chat.retention })}</p>
                  <button type="button" className="btn btn-quiet" onClick={() => dispatch({ type: "closeHistory" })}>{w.backToChat}</button>
                </div>
              ) : (
                <>
                  <div className="chat-body" aria-live="polite">
                    {chat.note && <p className="error" role="status">{chat.note}</p>}
                    {chat.turns.length === 0 && (
                      <div>
                        <p dir="auto" style={{ marginBlockStart: 0 }}>{t.ask.intro}</p>
                        <p className="muted" style={{ marginBlockEnd: ".3rem" }}>{t.ask.examplesTitle}</p>
                        <div className="chat-chips">
                          {t.ask.examples.map((ex) => (
                            <button key={ex} type="button" className="chat-chip" disabled={chat.busy} onClick={() => submit(ex)} dir="auto">{ex}</button>
                          ))}
                        </div>
                      </div>
                    )}
                    {chat.turns.map((m, i) => (
                      <div key={i} className={`chat-msg chat-${m.role}`} aria-label={m.role === "user" ? t.ask.you : t.ask.assistant}>
                        {m.error ? <p className="error" role="alert" style={{ margin: 0 }}>{m.error}</p>
                          : m.reply ? <ChatAnswer reply={m.reply} />
                          : <p dir="auto" style={{ whiteSpace: "pre-wrap", margin: 0 }}>{m.content}</p>}
                      </div>
                    ))}
                    {chat.busy && <p className="muted" role="status">{t.ask.sending}</p>}
                    <div ref={endRef} />
                  </div>

                  <form className="chat-form" onSubmit={(e) => { e.preventDefault(); submit(text); }}>
                    {context && (
                      <span className="chat-context">
                        <span>{fill(w.context, { label: context.label })}</span>
                        <button type="button" className="chat-icon-btn" onClick={() => setDismissed(context.id)} aria-label={w.removeContext} title={w.removeContext}>×</button>
                      </span>
                    )}
                    <label className="sr-only" htmlFor="chat-input">{label}</label>
                    <textarea
                      id="chat-input"
                      ref={input}
                      value={text}
                      rows={2}
                      maxLength={2000}
                      dir="auto"
                      placeholder={t.ask.placeholder}
                      onChange={(e) => setText(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                          e.preventDefault();
                          submit(text);
                        }
                      }}
                    />
                    <button className="btn" type="submit" disabled={chat.busy || !text.trim() || !available}>{chat.busy ? t.ask.sending : t.ask.send}</button>
                  </form>
                </>
              )}
            </>
          )}
        </div>
  ) : null;

  return (
    <div className="chat-root" onKeyDown={onKeyDown}>
      {dockedHere && slot ? createPortal(panelEl, slot) : panelEl}

      {s.notice && !available && (
        <p className="chat-notice" role="status">{t.ask.notOn}</p>
      )}
      {!dockedHere && (
      <button
        ref={launcher}
        type="button"
        className="chat-launcher"
        aria-label={label}
        aria-expanded={isOpen}
        aria-disabled={!available}
        title={available ? label : t.ask.notOn}
        data-disabled={!available}
        onClick={() => dispatch({ type: "launcher" })}
      >
        <svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
        </svg>
      </button>
      )}
    </div>
  );
}
