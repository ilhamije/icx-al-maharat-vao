"use client";

import { ActionCard } from "@/components/ActionCard";
import { EvidenceTable } from "@/components/EvidenceTable";
import { MakeMission } from "@/components/MakeMission";
import { Icon } from "@/components/Icon";
import { dataNote, formatSeconds, toolTarget, type ProposedAction, type Reply } from "@/lib/chat";
import { fill } from "@/lib/findings";
import { formatDate, formatDateTime } from "@/lib/format";
import { titleFrom } from "@/lib/missions";
import { useI18n } from "@/lib/i18n/provider";
import { countText } from "@/lib/plural";

// One answer of the assistant, laid out as the scope's S02: who handled it, a row per tool call (what it read, how many rows, how long), the
// text, then the query and rows behind every figure (the trust feature), then how fresh the data is.
// A mission or a reminder the answer prepared (2026-12-18) is a card right under the text, waiting for the person's confirm. Such an answer has
// no "Make this a mission" button: the card already is the mission, and a second way to make it would make two.
export function ChatAnswer({ reply, question, onAction }: { reply: Reply; question?: string; onAction: (a: ProposedAction) => void }) {
  const { t, lang } = useI18n();
  const note = dataNote(reply.data);
  const time = reply.data.data_time ? formatDateTime(reply.data.data_time, lang) : "";
  const room = reply.department ? (t.office.rooms.list as Record<string, { name: string } | undefined>)[reply.department]?.name ?? reply.department : null;
  const day = (d: string) => formatDate(`${d}T12:00:00Z`, lang);
  const calls = reply.calls ?? [];
  const actions = reply.actions ?? [];
  return (
    <>
      {room && (
        <p className="chat-route">
          <Icon name="arrow" size={14} />
          <span>{t.ask.route} <b>{room}</b></span>
        </p>
      )}
      {calls.length > 0 && (
        <ul className="chat-calls" aria-label={t.ask.toolsLabel}>
          {calls.map((c, i) => {
            const target = c.ok && c.evidence !== null ? toolTarget(reply.evidence[c.evidence]) : null;
            return (
              <li key={i} className={c.ok ? "chat-call" : "chat-call chat-call-bad"}>
                <i aria-hidden="true" />
                <code dir="ltr">{c.tool}</code>
                {target ? (
                  <span className="chat-call-what">
                    <bdi dir="ltr">{target.model}</bdi>
                    {target.from || target.to ? <> · <bdi dir="ltr">{target.from ? day(target.from) : "…"} – {target.to ? day(target.to) : "…"}</bdi></> : null}
                    {target.asOf ? <> · {fill(t.ask.asOf, { date: day(target.asOf) })}</> : null}
                  </span>
                ) : (
                  <span className="chat-call-what">{c.ok ? "" : t.ask.toolFailed}</span>
                )}
                <em>
                  {c.rows !== null && <>{countText(t.ask.toolRows, c.rows, lang)} · </>}
                  <bdi dir="ltr">{formatSeconds(c.ms)}</bdi>
                </em>
              </li>
            );
          })}
        </ul>
      )}
      <p dir="auto" style={{ whiteSpace: "pre-wrap", marginBlock: 0 }}>{reply.answer}</p>
      {!reply.complete && <p className="error" role="status">{reply.stopped === "spend" ? t.ask.stoppedSpend : t.ask.incomplete}</p>}
      {actions.map((a) => <ActionCard key={a.id} action={a} onChange={onAction} />)}
      {reply.evidence.length > 0 && (
        <>
          <p className="muted" style={{ marginBlock: ".6rem 0" }}>{fill(t.ask.evidence, { n: reply.evidence.length })}</p>
          {reply.evidence.map((e, i) => <EvidenceTable key={i} e={e} />)}
        </>
      )}
      {note === "stale" && <p className="error" role="status">{fill(t.ask.stale, { time: time || "-" })}</p>}
      {note === "unproven" && <p className="muted">{t.ask.unproven}</p>}
      {note === "asOf" && <p className="muted">{fill(t.ask.dataAsOf, { time })}</p>}
      {question && actions.length === 0 && <MakeMission draft={{ title: titleFrom(question), detail: reply.answer, source: "chat" }} />}
    </>
  );
}
