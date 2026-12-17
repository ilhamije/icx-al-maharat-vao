"use client";

import { useState } from "react";
import { AddPeople, RenameConversation } from "@/components/MessengerDialogs";
import { MessageText } from "@/components/MessengerMessage";
import type { Me } from "@/lib/api";
import { fill } from "@/lib/findings";
import { formatDateTime } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { call, type Detail } from "@/lib/messenger";
import { countText } from "@/lib/plural";

type Props = { detail: Detail; me: Me; retention: number; onReload: () => void; onLeft: () => void; onPinsChanged: () => void };

// Who is in the conversation, what is pinned, and what its owner (for a channel also management) may change.
export function ConversationDetails({ detail, me, retention, onReload, onLeft, onPinsChanged }: Props) {
  const { t, lang } = useI18n();
  const m = t.messenger;
  const c = detail.conversation;
  const [dialog, setDialog] = useState<"add" | "rename" | null>(null);
  const [leaving, setLeaving] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  async function act(path: string, method: "POST" | "PATCH" | "DELETE", body: unknown, then: () => void) {
    setBusy(true);
    setFailed(false);
    try {
      await call(path, method, body);
      then();
    } catch {
      setFailed(true);
    }
    setBusy(false);
  }
  const base = `/conversations/${c.id}`;

  return (
    <div className="mg-details">
      {failed && <p className="error" role="alert">{m.actionFailed}</p>}
      {c.topic && <p dir="auto">{c.topic}</p>}
      <p className="muted small">{fill(m.membersOnly, { n: retention })}</p>
      <label className="check"><input type="checkbox" checked={c.muted} disabled={busy} onChange={(e) => void act(`${base}/mute`, "POST", { muted: e.target.checked }, onReload)} /><span>{m.mute}</span></label>

      <h3>{m.pinned}</h3>
      {detail.pinned.length === 0 ? <p className="muted small">{m.noPins}</p> : (
        <ul className="mg-pins">
          {detail.pinned.map((x) => (
            <li key={x.id}>
              <small className="muted"><b dir="auto">{x.author.name}</b> · {formatDateTime(x.created_at, lang)}</small>
              <MessageText message={x} />
              <button type="button" className="linkbtn small" disabled={busy} onClick={() => void act(`/messages/${x.id}/pin`, "DELETE", undefined, onPinsChanged)}>{m.unpin}</button>
            </li>
          ))}
        </ul>
      )}

      <h3>{countText(m.members, detail.members.length, lang)}</h3>
      <ul className="mg-people">
        {detail.members.map((p) => (
          <li key={p.id}>
            <span dir="auto">{p.name}</span>
            <small className="muted">{[p.id === me.id && m.you, p.role === "owner" && c.kind !== "direct" && m.owner, !p.active && m.inactive].filter(Boolean).join(" · ")}</small>
            {detail.may_manage && p.id !== me.id && (
              <button type="button" className="linkbtn small" disabled={busy} aria-label={`${m.removePerson}: ${p.name}`} onClick={() => void act(`${base}/members/${p.id}`, "DELETE", undefined, onReload)}>{m.removePerson}</button>
            )}
          </li>
        ))}
      </ul>

      {c.kind !== "direct" && (
        <div className="row">
          {detail.may_manage && (
            <>
              {!c.archived && <button type="button" className="btn btn-quiet" onClick={() => setDialog("add")}>{m.addPeople}</button>}
              <button type="button" className="btn btn-quiet" onClick={() => setDialog("rename")}>{m.rename}</button>
              <button type="button" className="btn btn-quiet" disabled={busy} onClick={() => void act(base, "PATCH", { archived: !c.archived }, onReload)}>{c.archived ? m.reopen : m.archive}</button>
            </>
          )}
          {!leaving && <button type="button" className="btn btn-danger" onClick={() => setLeaving(true)}>{m.leave}</button>}
        </div>
      )}
      {leaving && (
        <div className="mg-ask" role="alertdialog" aria-label={m.leaveAsk}>
          <p>{m.leaveAsk}</p>
          <div className="row">
            <button type="button" className="btn btn-danger" disabled={busy} onClick={() => void act(`${base}/members/${me.id}`, "DELETE", undefined, onLeft)}>{m.leaveYes}</button>
            <button type="button" className="btn btn-quiet" autoFocus onClick={() => setLeaving(false)}>{m.cancel}</button>
          </div>
        </div>
      )}
      {dialog === "add" && <AddPeople conversation={c} there={detail.members.map((p) => p.id)} onClose={() => setDialog(null)} onDone={() => { setDialog(null); onReload(); }} />}
      {dialog === "rename" && <RenameConversation conversation={c} onClose={() => setDialog(null)} onDone={() => { setDialog(null); onReload(); }} />}
    </div>
  );
}
