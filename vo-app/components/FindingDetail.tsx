"use client";

import { useState } from "react";
import { ProposalCard } from "@/components/ProposalCard";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { pick, fill, type Decision, type FindingDetail as Detail, type Proposal } from "@/lib/findings";
import { useI18n } from "@/lib/i18n/provider";

type Props = {
  finding: Detail;
  onChanged: (d: Detail) => void;
  onDecided: () => void; // the list must refresh
  onConflict: () => void;
};

const DECISIONS: Decision[] = ["valid", "error", "fraud"];

export function FindingDetail({ finding, onChanged, onDecided, onConflict }: Props) {
  const { t, lang } = useI18n();
  const { me } = useAuth();
  const f = t.findings;
  const caps = me?.capabilities ?? [];
  const canDecide = caps.includes("decide_findings") && finding.status === "open";
  const canApprove = caps.includes("approve_proposals");

  const [decision, setDecision] = useState<Decision | null>(null);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function ack() {
    setBusy(true);
    try {
      const res = await apiFetch(`/findings/${finding.id}/ack`, { method: "POST" });
      if (res.ok) onChanged((await res.json()) as Detail);
    } finally {
      setBusy(false);
    }
  }

  async function submitDecision(e: React.FormEvent) {
    e.preventDefault();
    if (!decision) return;
    setBusy(true);
    setError(null);
    try {
      const res = await apiFetch(`/review/findings/${finding.id}/decision`, {
        method: "POST",
        body: JSON.stringify({ decision, comment: comment.trim() || null }),
      });
      if (res.ok) {
        onChanged((await res.json()) as Detail);
        onDecided();
      } else if (res.status === 409) {
        setError(f.errors.conflict);
        onConflict();
      } else {
        setError(f.errors.generic);
      }
    } catch {
      setError(f.errors.generic);
    } finally {
      setBusy(false);
    }
  }

  function proposalChanged(p: Proposal) {
    onChanged({ ...finding, proposals: finding.proposals.map((x) => (x.id === p.id ? p : x)) });
  }

  return (
    <article className="card detail" aria-live="polite">
      <div className="detail-head">
        <span className={`pill sev-${finding.severity}`}>{f.severity[finding.severity]}</span>
        {finding.source === "demo" && <span className="pill demo">{f.demo}</span>}
        {finding.status === "resolved" && <span className="pill state-approved">{f.state.resolved}</span>}
      </div>
      <h2>{pick(lang, finding.title_en, finding.title_ar)}</h2>

      <dl className="facts">
        <div><dt>{f.score}</dt><dd dir="ltr">{finding.score} / 100</dd></div>
        <div><dt>{f.reference}</dt><dd dir="ltr">{finding.reference}</dd></div>
        <div><dt>{f.rule}</dt><dd dir="ltr">{finding.rule_code} · {f.layers[finding.layer]}</dd></div>
        <div><dt>{f.detected}</dt><dd dir="ltr">{new Date(finding.created_at).toLocaleString("en-GB", { hour12: false })}</dd></div>
      </dl>

      <h3>{f.why}</h3>
      <p>{pick(lang, finding.explanation_en, finding.explanation_ar)}</p>

      {finding.evidence.length > 0 && (
        <>
          <h3>{f.evidence}</h3>
          <dl className="facts">
            {finding.evidence.map((e, i) => (
              <div key={i}><dt>{pick(lang, e.label_en, e.label_ar)}</dt><dd>{e.value}</dd></div>
            ))}
          </dl>
        </>
      )}

      <div className="row ack-row">
        {finding.acked_by_me ? (
          <span className="ok">{f.acked}</span>
        ) : (
          <button type="button" className="btn-quiet" onClick={ack} disabled={busy}>{f.ack}</button>
        )}
        {finding.ack_count > 0 && <span className="muted small">{fill(f.ackedBy, { n: finding.ack_count })}</span>}
      </div>

      {finding.status === "resolved" && finding.decision && (
        <div className="decided">
          <strong>{f.decidedAs}: {f.review.decisions[finding.decision]}</strong>
          {finding.decided_by_name && <span> {f.decidedBy} {finding.decided_by_name}</span>}
          {finding.decision_comment && <p className="muted">{finding.decision_comment}</p>}
        </div>
      )}

      {canDecide && (
        <form onSubmit={submitDecision} className="decision-form">
          <h3>{f.review.title}</h3>
          <div className="choices" role="radiogroup" aria-label={f.review.title}>
            {DECISIONS.map((d) => (
              <label key={d} className={`choice choice-${d}`} data-checked={decision === d}>
                <input type="radio" name="decision" value={d} checked={decision === d} onChange={() => setDecision(d)} />
                <strong>{f.review.decisions[d]}</strong>
                <small>{f.review.help[d]}</small>
              </label>
            ))}
          </div>
          <label className="field">
            <span>{f.review.comment}</span>
            <textarea rows={2} value={comment} onChange={(e) => setComment(e.target.value)} maxLength={2000} />
          </label>
          {error && <p className="error" role="alert">{error}</p>}
          <button className="btn" type="submit" disabled={busy || !decision}>{busy ? f.review.saving : f.review.submit}</button>
        </form>
      )}

      <h3>{f.proposals.title}</h3>
      {finding.proposals.length === 0 ? (
        <p className="muted">{f.proposals.none}</p>
      ) : (
        finding.proposals.map((p) => (
          <ProposalCard key={p.id + p.state + p.summary} proposal={p} canApprove={canApprove} onChanged={proposalChanged} />
        ))
      )}
    </article>
  );
}
