"use client";

import { EvidenceTable } from "@/components/EvidenceTable";
import { dataNote, type Reply } from "@/lib/chat";
import { fill } from "@/lib/findings";
import { formatDateTime } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";

// One answer of the assistant: the text, then the query and rows behind every figure (the trust feature), then how fresh the data is.
export function ChatAnswer({ reply }: { reply: Reply }) {
  const { t, lang } = useI18n();
  const note = dataNote(reply.data);
  const time = reply.data.data_time ? formatDateTime(reply.data.data_time, lang) : "";
  return (
    <>
      <p dir="auto" style={{ whiteSpace: "pre-wrap", marginBlock: 0 }}>{reply.answer}</p>
      {!reply.complete && <p className="error" role="status">{reply.stopped === "spend" ? t.ask.stoppedSpend : t.ask.incomplete}</p>}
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
