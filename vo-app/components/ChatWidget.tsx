"use client";

import { useEffect, useReducer, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { AgentMark } from "@/components/AgentMark";
import { ChatAnswer } from "@/components/ChatAnswer";
import { sessionLabel, spendMessageKey } from "@/lib/chat";
import { useChatDockSlot, useChatPane, usePendingQuestion } from "@/lib/chatDock";
import { escape, INITIAL, reduce } from "@/lib/chatWidget";
import { fill } from "@/lib/findings";
import { formatDateTime } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { useCurrentPageContext } from "@/lib/pageContext";
import { useChat } from "@/lib/useChat";

// "Ask the Accountant": the chat pane beside the sidebar. Mounted once in the Shell, so the conversation is kept while people move between pages
// and while the pane is closed. The pane is opened by the button in the header (see ChatToggle); this component only draws the panel into it.
export function ChatWidget() {
  const { t, lang } = useI18n();
  const w = t.chatWidget;
  const chat = useChat();
  const pageContext = useCurrentPageContext();
  const available = chat.available === true;
  const limit = spendMessageKey(chat.spend); // a reached spend cap: no new question until it resets
  const canAsk = available && !limit && !chat.paused;
  const { open, close } = useChatPane();
  const slot = useChatDockSlot();
  const [s, dispatch] = useReducer(reduce, INITIAL);
  const [text, setText] = useState("");
  const [dismissed, setDismissed] = useState<string | null>(null); // the context id whose chip the person removed
  const [confirming, setConfirming] = useState(false);
  const input = useRef<HTMLTextAreaElement>(null);
  const endRef = useRef<HTMLDivElement>(null);

  const context = pageContext && pageContext.id !== dismissed ? pageContext : null;
  const { pending, takePending } = usePendingQuestion();

  // A question asked from the Office command bar: sent here once the chat knows it is switched on. While the chat is busy it waits.
  useEffect(() => {
    if (pending === null || !available || chat.busy) return;
    const q = takePending();
    if (q) {
      dispatch({ type: "closeHistory" });
      void chat.send(q, context);
    }
  }, [pending, available, chat, context, takePending]);

  // Focus: the input when the pane opens.
  useEffect(() => {
    if (open && !s.history) input.current?.focus();
  }, [open, s.history]);

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: "end" });
  }, [chat.turns, chat.busy, open]);

  function onKeyDown(e: React.KeyboardEvent) {
    if (e.key !== "Escape") return;
    e.stopPropagation();
    const a = escape(s);
    if (a) dispatch(a);
    else close();
  }

  function submit(message: string) {
    const q = message.trim();
    if (!q || chat.busy || !canAsk) return;
    setText("");
    void chat.send(q, context);
  }

  const label = t.ask.title;

  const panelEl = (
    <div className="chat-panel" role="region" aria-label={label} onKeyDown={onKeyDown}>
      <header className="chat-head">
        <h2 className="chat-title"><AgentMark size={22} busy={chat.busy} /><span>{label}</span></h2>
        <div className="chat-tools">
          <button type="button" className="chat-icon-btn" onClick={() => { void chat.open(""); setConfirming(false); dispatch({ type: "closeHistory" }); }} disabled={chat.busy || !available} aria-label={t.ask.newChat} title={t.ask.newChat}>＋</button>
          <button type="button" className="chat-icon-btn" onClick={() => dispatch({ type: "toggleHistory" })} aria-pressed={s.history} aria-label={w.history} title={w.history}>☰</button>
          <button type="button" className="chat-icon-btn" onClick={close} aria-label={w.close} title={w.close}>×</button>
        </div>
      </header>

      {!available ? (
        <div className="chat-body">
          <p className="muted" role="status">{t.ask.notOn}</p>
        </div>
      ) : s.history ? (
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
                <p className="muted small chat-scope">{w.scope}</p>
                <p className="muted" style={{ marginBlockEnd: ".3rem" }}>{t.ask.examplesTitle}</p>
                <div className="chat-chips">
                  {t.ask.examples.map((ex) => (
                    <button key={ex} type="button" className="chat-chip" disabled={chat.busy || !canAsk} onClick={() => submit(ex)} dir="auto">{ex}</button>
                  ))}
                </div>
              </div>
            )}
            {chat.turns.map((m, i) => (
              <div key={i} className={`chat-msg chat-${m.role}`} aria-label={m.role === "user" ? t.ask.you : t.ask.assistant}>
                {m.error ? <p className="error" role="alert" style={{ margin: 0 }}>{m.error}</p>
                  : m.reply ? <ChatAnswer reply={m.reply} question={chat.turns[i - 1]?.role === "user" ? chat.turns[i - 1].content : undefined} onAction={chat.updateAction} />
                  : <p dir="auto" style={{ whiteSpace: "pre-wrap", margin: 0 }}>{m.content}</p>}
              </div>
            ))}
            {chat.busy && <p className="muted" role="status">{t.ask.sending}</p>}
            <div ref={endRef} />
          </div>

          <form className="chat-form" onSubmit={(e) => { e.preventDefault(); submit(text); }}>
            {chat.paused && <p className="error" role="status" style={{ margin: 0 }}>{t.ask.paused}</p>}
            {limit && !chat.paused && (
              <p className="error" role="status" style={{ margin: 0 }}>
                {fill(t.ask[limit], { time: chat.spend.resets_at ? formatDateTime(chat.spend.resets_at, lang) : "-" })}
              </p>
            )}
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
              disabled={!!limit || chat.paused}
              placeholder={t.ask.placeholder}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault();
                  submit(text);
                }
              }}
            />
            <button className="btn" type="submit" disabled={chat.busy || !text.trim() || !canAsk}>{chat.busy ? t.ask.sending : t.ask.send}</button>
          </form>
        </>
      )}
    </div>
  );

  return slot ? createPortal(panelEl, slot) : null;
}
