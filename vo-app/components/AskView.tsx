"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { apiFetch } from "@/lib/api";
import { dataNote, sessionLabel, turnsFrom, type ChatReply, type Reply, type SessionDetail, type SessionSummary, type Turn } from "@/lib/chat";
import { EvidenceTable } from "@/components/EvidenceTable";
import { fill } from "@/lib/findings";
import { formatDateTime } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";

function Answer({ reply }: { reply: Reply }) {
  const { t, lang } = useI18n();
  const note = dataNote(reply.data);
  const time = reply.data.data_time ? formatDateTime(reply.data.data_time, lang) : "";
  return (
    <>
      <p dir="auto" style={{ whiteSpace: "pre-wrap", marginBlock: 0 }}>{reply.answer}</p>
      {!reply.complete && <p className="error" role="status">{t.ask.incomplete}</p>}
      {reply.evidence.length > 0 && (
        <>
          <p className="muted" style={{ marginBlock: ".6rem 0" }}>{fill(t.ask.evidence, { n: reply.evidence.length })}</p>
          {reply.evidence.map((e, i) => <EvidenceTable key={i} e={e} />)}
        </>
      )}
      {note === "stale" && <p className="error" role="status">{fill(t.ask.stale, { time: time || "-" })}</p>}
      {note === "unproven" && <p className="muted">{t.ask.unproven}</p>}
      {note === "asOf" && <p className="muted">{fill(t.ask.dataAsOf, { time })}</p>}
    </>
  );
}

export function AskView({ compact = false }: { compact?: boolean }) {
  const { t } = useI18n();
  const [turns, setTurns] = useState<Turn[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [available, setAvailable] = useState<boolean | null>(null);
  const [retention, setRetention] = useState(90);
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [active, setActive] = useState<string | null>(null); // null = a new conversation that has not been answered yet
  const [confirming, setConfirming] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement>(null);

  const loadList = useCallback(async () => {
    try {
      const r = await apiFetch("/chat/sessions");
      if (r.ok) setSessions((await r.json()) as SessionSummary[]);
    } catch {
      // the list is a convenience; the conversation itself still works
    }
  }, []);

  useEffect(() => {
    apiFetch("/chat/status")
      .then(async (r) => {
        if (!r.ok) return setAvailable(false);
        const s = (await r.json()) as { available: boolean; retention_days?: number };
        setAvailable(s.available);
        if (s.retention_days) setRetention(s.retention_days);
      })
      .catch(() => setAvailable(false));
    void loadList();
  }, [loadList]);

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: "end" });
  }, [turns, busy]);

  async function open(id: string) {
    if (busy) return;
    setNote(null);
    setConfirming(false);
    if (!id) {
      setActive(null);
      setTurns([]);
      return;
    }
    try {
      const r = await apiFetch(`/chat/sessions/${id}`);
      if (r.ok) {
        const d = (await r.json()) as SessionDetail;
        setActive(d.id);
        setTurns(turnsFrom(d.messages));
      } else if (r.status === 404) {
        setNote(t.ask.gone); // deleted meanwhile (for example by the retention rule)
        setActive(null);
        setTurns([]);
        void loadList();
      } else {
        setNote(t.ask.loadFailed);
      }
    } catch {
      setNote(t.ask.network);
    }
  }

  async function send(message: string) {
    const q = message.trim();
    if (!q || busy) return;
    setTurns((p) => [...p, { role: "user", content: q }]);
    setText("");
    setBusy(true);
    setNote(null);
    setConfirming(false);
    try {
      // Only the question and the conversation id go to the server: it reads the earlier turns from its own record.
      const res = await apiFetch("/chat", { method: "POST", body: JSON.stringify({ message: q, session_id: active }) });
      if (res.ok) {
        const reply = (await res.json()) as ChatReply;
        setActive(reply.session_id);
        setTurns((p) => [...p, { role: "assistant", content: reply.answer, reply }]);
        void loadList();
      } else {
        let error: string = t.ask.failed;
        if (res.status === 503) error = t.ask.notOn;
        else if (res.status === 404) error = t.ask.gone;
        else if (res.status === 409) {
          const body = (await res.json().catch(() => null)) as { detail?: { code?: string } } | null;
          error = body?.detail?.code === "conversation_full" ? t.ask.tooLong : t.ask.noData;
        }
        setTurns((p) => [...p, { role: "assistant", content: "", error }]);
      }
    } catch {
      setTurns((p) => [...p, { role: "assistant", content: "", error: t.ask.network }]);
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!active || busy) return;
    try {
      const r = await apiFetch(`/chat/sessions/${active}`, { method: "DELETE" });
      if (r.ok || r.status === 404) {
        setActive(null);
        setTurns([]);
        setConfirming(false);
        await loadList();
      } else {
        setNote(t.ask.failed);
      }
    } catch {
      setNote(t.ask.network);
    }
  }

  return (
    <div className={compact ? "ask ask-compact" : "ask"} style={compact ? undefined : { maxWidth: 820 }}>
      {available === false && <p className="banner-info" role="status">{t.ask.notOn}</p>}

      <section className="card" aria-label={t.ask.conversations}>
        <div className="row" style={{ flexWrap: "wrap", alignItems: "center" }}>
          <label className="field" style={{ marginBlockEnd: 0, flex: "1 1 240px" }}>
            <span>{t.ask.conversations}</span>
            <select value={active ?? ""} disabled={busy} onChange={(e) => void open(e.target.value)} style={{ width: "100%" }}>
              <option value="">{t.ask.newChat}</option>
              {sessions.map((s) => (
                <option key={s.id} value={s.id}>{sessionLabel(s, t.ask.untitled)}</option>
              ))}
            </select>
          </label>
          {active && !confirming && (
            <button className="btn btn-quiet" type="button" disabled={busy} onClick={() => setConfirming(true)}>{t.ask.deleteChat}</button>
          )}
        </div>
        {confirming && (
          <div role="alertdialog" aria-label={t.ask.deleteChat} style={{ marginBlockStart: ".75rem" }}>
            <p style={{ marginBlock: "0 .5rem" }}>{t.ask.deleteConfirm}</p>
            <div className="row">
              <button className="btn" type="button" onClick={() => void remove()}>{t.ask.deleteYes}</button>
              <button className="btn btn-quiet" type="button" onClick={() => setConfirming(false)}>{t.ask.deleteNo}</button>
            </div>
          </div>
        )}
        {note && <p className="error" role="status" style={{ marginBlock: ".6rem 0" }}>{note}</p>}
        <p className="muted" style={{ marginBlock: ".6rem 0" }}>{fill(t.ask.private, { days: retention })}</p>
      </section>

      {turns.length === 0 && (
        <section className="card">
          {!compact && <p dir="auto" style={{ marginBlockStart: 0 }}>{t.ask.intro}</p>}
          <p className="muted" style={{ marginBlockEnd: ".3rem", marginBlockStart: 0 }}>{t.ask.examplesTitle}</p>
          <div className="row ask-examples" style={{ flexWrap: "wrap" }}>
            {t.ask.examples.map((ex) => (
              <button key={ex} type="button" className="btn btn-quiet" disabled={busy || available !== true} onClick={() => send(ex)} dir="auto">{ex}</button>
            ))}
          </div>
        </section>
      )}

      <div aria-live="polite" className="ask-turns">
        {turns.map((m, i) => (
          <section key={i} className="card" aria-label={m.role === "user" ? t.ask.you : t.ask.assistant}>
            <p className="muted" style={{ marginBlock: "0 .3rem" }}>{m.role === "user" ? t.ask.you : t.ask.assistant}</p>
            {m.error ? <p className="error" role="alert" style={{ marginBlockEnd: 0 }}>{m.error}</p>
              : m.reply ? <Answer reply={m.reply} /> : <p dir="auto" style={{ whiteSpace: "pre-wrap", marginBlock: 0 }}>{m.content}</p>}
          </section>
        ))}
        {busy && <p className="muted" role="status">{t.ask.sending}</p>}
      </div>
      <div ref={endRef} />

      <form
        onSubmit={(e) => {
          e.preventDefault();
          void send(text);
        }}
        style={{ marginBlockStart: "1rem" }}
      >
        <label className="field">
          <span>{t.ask.title}</span>
          <textarea
            value={text}
            rows={2}
            maxLength={2000}
            dir="auto"
            placeholder={t.ask.placeholder}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                void send(text);
              }
            }}
            style={{ width: "100%" }}
          />
        </label>
        <div className="row">
          <button className="btn" type="submit" disabled={busy || !text.trim() || available !== true}>{busy ? t.ask.sending : t.ask.send}</button>
          {(turns.length > 0 || active) && <button className="btn btn-quiet" type="button" disabled={busy} onClick={() => void open("")}>{t.ask.newChat}</button>}
        </div>
        <p className="muted">{t.ask.limits}</p>
      </form>
    </div>
  );
}
