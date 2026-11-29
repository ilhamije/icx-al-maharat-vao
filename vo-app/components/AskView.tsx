"use client";

import { useEffect, useRef, useState } from "react";
import { apiFetch } from "@/lib/api";
import { columnsOf, dataNote, historyFor, sourceText, type ChatReply, type Evidence, type Turn } from "@/lib/chat";
import { fill } from "@/lib/findings";
import { formatAmount, formatDateTime } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";

function EvidenceTable({ e }: { e: Evidence }) {
  const { t, lang } = useI18n();
  const cols = columnsOf(e.rows);
  const label = (c: string) => (t.ask.columns as Record<string, string>)[c] ?? c;
  return (
    <details className="card" style={{ marginBlockStart: ".5rem" }}>
      <summary dir="auto">{e.title}</summary>
      <p className="muted" dir="auto">{e.note}</p>
      {e.rows.length === 0 ? (
        <p className="muted">{t.ask.empty}</p>
      ) : (
        <div style={{ overflowX: "auto" }}>
          <table>
            <thead>
              <tr>{cols.map((c) => <th key={c} scope="col">{label(c)}</th>)}</tr>
            </thead>
            <tbody>
              {e.rows.map((r, i) => (
                <tr key={i}>
                  {cols.map((c) => (
                    <td key={c} dir={typeof r[c] === "number" ? "ltr" : "auto"} style={typeof r[c] === "number" ? { textAlign: "end" } : undefined}>
                      {typeof r[c] === "number" ? (c === "documents" || c === "lines" ? r[c] : formatAmount(r[c] as number, lang)) : r[c]}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {e.truncated && <p className="muted">{t.ask.truncated}</p>}
      <p className="muted" style={{ marginBlockEnd: ".2rem" }}>{t.ask.source}</p>
      <pre dir="ltr" style={{ margin: 0, whiteSpace: "pre-wrap", overflowWrap: "anywhere", fontSize: ".85rem" }}>{sourceText(e.source)}</pre>
    </details>
  );
}

function Answer({ reply }: { reply: ChatReply }) {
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

export function AskView() {
  const { t } = useI18n();
  const [turns, setTurns] = useState<Turn[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [available, setAvailable] = useState<boolean | null>(null);
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    apiFetch("/chat/status")
      .then(async (r) => setAvailable(r.ok ? ((await r.json()) as { available: boolean }).available : false))
      .catch(() => setAvailable(false));
  }, []);

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: "end" });
  }, [turns, busy]);

  async function send(message: string) {
    const q = message.trim();
    if (!q || busy) return;
    const history = historyFor(turns);
    setTurns((p) => [...p, { role: "user", content: q }]);
    setText("");
    setBusy(true);
    try {
      const res = await apiFetch("/chat", { method: "POST", body: JSON.stringify({ message: q, history }) });
      if (res.ok) {
        const reply = (await res.json()) as ChatReply;
        setTurns((p) => [...p, { role: "assistant", content: reply.answer, reply }]);
      } else {
        const error = res.status === 503 ? t.ask.notOn : res.status === 409 ? t.ask.noData : t.ask.failed;
        setTurns((p) => [...p, { role: "assistant", content: "", error }]);
      }
    } catch {
      setTurns((p) => [...p, { role: "assistant", content: "", error: t.ask.network }]);
    } finally {
      setBusy(false);
    }
  }

  if (available === false && turns.length === 0) return <p className="banner-info" role="status">{t.ask.notOn}</p>;

  return (
    <div style={{ maxWidth: 820 }}>
      {turns.length === 0 && (
        <section className="card">
          <p dir="auto" style={{ marginBlockStart: 0 }}>{t.ask.intro}</p>
          <p className="muted" style={{ marginBlockEnd: ".3rem" }}>{t.ask.examplesTitle}</p>
          <div className="row" style={{ flexWrap: "wrap" }}>
            {t.ask.examples.map((ex) => (
              <button key={ex} type="button" className="btn btn-quiet" disabled={busy || available === null} onClick={() => send(ex)} dir="auto">{ex}</button>
            ))}
          </div>
        </section>
      )}

      <div aria-live="polite">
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
          <button className="btn" type="submit" disabled={busy || !text.trim() || available === false}>{busy ? t.ask.sending : t.ask.send}</button>
          {turns.length > 0 && <button className="btn btn-quiet" type="button" disabled={busy} onClick={() => setTurns([])}>{t.ask.newChat}</button>}
        </div>
        <p className="muted">{t.ask.limits}</p>
      </form>
    </div>
  );
}
