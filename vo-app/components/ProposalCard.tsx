"use client";

import { useState } from "react";
import { apiFetch } from "@/lib/api";
import { checkLines, fill, totalsOf, type Proposal, type ProposalLine } from "@/lib/findings";
import { formatAmount } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";

type Props = {
  proposal: Proposal;
  currency: string;
  // The reviewer may edit a draft while the finding is open; the decision form owns approve and reject.
  canEdit: boolean;
  // The finding is already decided but this draft is still open (the second call failed): offer approve and reject here.
  standalone: boolean;
  onChanged: (p: Proposal) => void;
  onEditingChange?: (editing: boolean) => void;
};

export function ProposalCard({ proposal, currency, canEdit, standalone, onChanged, onEditingChange }: Props) {
  const { t, lang } = useI18n();
  const f = t.findings.proposals;
  const g = t.findings;
  const [editing, setEditingState] = useState(false);
  const [summary, setSummary] = useState(proposal.summary);
  const [lines, setLines] = useState<ProposalLine[]>(proposal.lines);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const draft = proposal.state === "draft";
  const shown = editing ? lines : proposal.lines;
  const check = checkLines(shown);
  const totals = totalsOf(shown);

  function setEditing(v: boolean) {
    setEditingState(v);
    onEditingChange?.(v);
  }

  async function call(path: string, init: RequestInit): Promise<Proposal | null> {
    setBusy(true);
    setError(null);
    try {
      const res = await apiFetch(path, init);
      if (res.ok) return (await res.json()) as Proposal;
      setError(res.status === 422 ? f.unbalanced : t.findings.errors.generic);
    } catch {
      setError(t.findings.errors.generic);
    } finally {
      setBusy(false);
    }
    return null;
  }

  async function save() {
    if (check === "invalid") return setError(f.notNumber);
    const p = await call(`/review/proposals/${proposal.id}`, {
      method: "PATCH",
      body: JSON.stringify({ summary: summary.trim(), lines }),
    });
    if (p) {
      setEditing(false);
      onChanged(p);
    }
  }

  async function decide(kind: "approve" | "reject") {
    const p = await call(`/review/proposals/${proposal.id}/${kind}`, {
      method: "POST",
      body: JSON.stringify({ comment: comment.trim() || null }),
    });
    if (p) onChanged(p);
  }

  function setLine(i: number, patch: Partial<ProposalLine>) {
    setLines((ls) => ls.map((l, j) => (j === i ? { ...l, ...patch } : l)));
  }

  // A zero on the unused side is noise in a journal: show a dash.
  const cell = (v: string) => (Number(v) === 0 || v.trim() === "" ? "—" : formatAmount(v, lang));

  return (
    <div className="proposal">
      <div className="proposal-head">
        <span className={`pill state-${proposal.state}`}>{f.state[proposal.state]}</span>
      </div>

      {editing ? (
        <label className="field">
          <span>{f.summary}</span>
          <textarea value={summary} onChange={(e) => setSummary(e.target.value)} rows={3} maxLength={4000} />
        </label>
      ) : (
        <p>{proposal.summary}</p>
      )}

      {(editing || proposal.lines.length > 0) && (
        <div className="table-wrap">
          <table className="lines">
            <caption className="sr-only">{fill(g.amountsIn, { currency })}</caption>
            <thead>
              <tr>
                <th scope="col">{f.account}</th>
                <th scope="col" className="num">{f.debit} <span className="muted">({currency})</span></th>
                <th scope="col" className="num">{f.credit} <span className="muted">({currency})</span></th>
                {editing && <th scope="col"><span className="sr-only">{f.removeLine}</span></th>}
              </tr>
            </thead>
            <tbody>
              {shown.map((l, i) => (
                <tr key={i}>
                  {editing ? (
                    <>
                      <td><input aria-label={f.account} value={l.account} onChange={(e) => setLine(i, { account: e.target.value })} /></td>
                      <td><input className="num" aria-label={f.debit} dir="ltr" inputMode="decimal" value={l.debit} onChange={(e) => setLine(i, { debit: e.target.value })} /></td>
                      <td><input className="num" aria-label={f.credit} dir="ltr" inputMode="decimal" value={l.credit} onChange={(e) => setLine(i, { credit: e.target.value })} /></td>
                      <td>
                        <button type="button" className="btn-quiet" onClick={() => setLines((ls) => ls.filter((_, j) => j !== i))}>{f.removeLine}</button>
                      </td>
                    </>
                  ) : (
                    <>
                      <td>{l.account}</td>
                      <td className="num" dir="ltr">{cell(l.debit)}</td>
                      <td className="num" dir="ltr">{cell(l.credit)}</td>
                    </>
                  )}
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr>
                <th scope="row">{g.totals}</th>
                <td className="num" dir="ltr"><strong>{formatAmount(totals.debit, lang)}</strong></td>
                <td className="num" dir="ltr"><strong>{formatAmount(totals.credit, lang)}</strong></td>
                {editing && <td />}
              </tr>
            </tfoot>
          </table>
        </div>
      )}
      {shown.length > 0 && (
        <p className={totals.balanced ? "ok" : "error"} role="status">
          {totals.balanced ? `✓ ${g.balanced}` : fill(g.notBalanced, { diff: formatAmount(totals.diff, lang) })}
        </p>
      )}
      {editing && (
        <button type="button" className="btn-quiet" onClick={() => setLines((ls) => [...ls, { account: "", debit: "0", credit: "0" }])}>
          {f.addLine}
        </button>
      )}
      {!editing && proposal.lines.length === 0 && <p className="muted">{f.adviceOnly}</p>}

      {!draft && proposal.decision_comment && <p className="muted">{proposal.decision_comment}</p>}

      {draft && canEdit && (
        <>
          {error && <p className="error" role="alert">{error}</p>}
          <div className="row">
            {editing ? (
              <>
                <button type="button" className="btn" disabled={busy || summary.trim() === ""} onClick={save}>{f.save}</button>
                <button type="button" className="btn-quiet" disabled={busy} onClick={() => { setEditing(false); setSummary(proposal.summary); setLines(proposal.lines); setError(null); }}>
                  {f.cancel}
                </button>
              </>
            ) : (
              <button type="button" className="btn-quiet" disabled={busy} onClick={() => setEditing(true)}>{g.editFix}</button>
            )}
          </div>
        </>
      )}

      {draft && standalone && (
        <>
          <label className="field">
            <span>{f.comment}</span>
            <input value={comment} onChange={(e) => setComment(e.target.value)} maxLength={2000} />
          </label>
          {error && <p className="error" role="alert">{error}</p>}
          <div className="row">
            <button type="button" className="btn" disabled={busy || check !== "ok"} onClick={() => decide("approve")}>{f.approve}</button>
            <button type="button" className="btn-quiet" disabled={busy} onClick={() => decide("reject")}>{f.reject}</button>
          </div>
        </>
      )}
    </div>
  );
}
