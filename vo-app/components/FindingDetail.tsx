"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { CopyButton } from "@/components/CopyButton";
import { MakeMission } from "@/components/MakeMission";
import { ProposalCard } from "@/components/ProposalCard";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { checkLines, fill, pick, type Decision, type FindingDetail as Detail, type Proposal } from "@/lib/findings";
import { ODOO_URL, formatDateTime, formatMoney, odooRecordUrl } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { titleFrom } from "@/lib/missions";
import { shortcutKey } from "@/lib/shortcuts";

type Props = {
  finding: Detail;
  onChanged: (d: Detail) => void;
  onDecided: () => void; // the list must refresh
  onConflict: () => void;
  onBack: () => void; // phone: leave the full-screen detail
};

const DECISIONS: Decision[] = ["valid", "error", "fraud"];
const KEYS: Record<string, Decision> = { v: "valid", e: "error", f: "fraud" };

export function FindingDetail({ finding, onChanged, onDecided, onConflict, onBack }: Props) {
  const { t, lang } = useI18n();
  const { me } = useAuth();
  const f = t.findings;
  const caps = me?.capabilities ?? [];
  const open = finding.status === "open";
  const canDecide = caps.includes("decide_findings") && open;
  const canApprove = caps.includes("approve_proposals");

  const [decision, setDecision] = useState<Decision | null>(null);
  const [fixAction, setFixAction] = useState<"approve" | "reject">("approve");
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [editingFix, setEditingFix] = useState(false);
  const seenFor = useRef<string | null>(null);

  const drafts = finding.proposals.filter((p) => p.state === "draft");
  const withFix = (decision === "error" || decision === "fraud") && drafts.length > 0 && canApprove;
  const fixUnbalanced = drafts.some((p) => checkLines(p.lines) !== "ok");
  const approving = withFix && fixAction === "approve" && !fixUnbalanced;

  // Opening a finding marks it as seen. One request per finding and visit; it is the same record the audit log keeps.
  useEffect(() => {
    if (finding.acked_by_me || seenFor.current === finding.id) return;
    seenFor.current = finding.id;
    apiFetch(`/findings/${finding.id}/ack`, { method: "POST" })
      .then(async (r) => (r.ok ? ((await r.json()) as Detail) : null))
      .then((d) => d && onChanged(d))
      .catch(() => undefined);
  }, [finding.id, finding.acked_by_me, onChanged]);

  // A different finding starts with a clean form.
  useEffect(() => {
    setDecision(null);
    setFixAction("approve");
    setComment("");
    setError(null);
    setEditingFix(false);
  }, [finding.id]);

  // If the fix cannot be approved, the only choice left is to reject it.
  useEffect(() => {
    if (fixUnbalanced) setFixAction("reject");
  }, [fixUnbalanced]);

  async function submit() {
    if (!decision || busy || editingFix) return;
    setBusy(true);
    setError(null);
    try {
      const res = await apiFetch(`/review/findings/${finding.id}/decision`, {
        method: "POST",
        body: JSON.stringify({ decision, comment: comment.trim() || null }),
      });
      if (res.status === 409) {
        setError(f.errors.conflict);
        onConflict();
        return;
      }
      if (!res.ok) {
        setError(f.errors.generic);
        return;
      }
      let latest = (await res.json()) as Detail;
      let failed = false;
      if (withFix) {
        for (const p of drafts) {
          const r = await apiFetch(`/review/proposals/${p.id}/${approving ? "approve" : "reject"}`, {
            method: "POST",
            body: JSON.stringify({ comment: comment.trim() || null }),
          });
          if (!r.ok) failed = true;
        }
        if (drafts.length) {
          const again = await apiFetch(`/findings/${finding.id}`);
          if (again.ok) latest = (await again.json()) as Detail;
        }
      }
      onChanged(latest);
      onDecided();
      if (failed) setError(f.partial);
    } catch {
      setError(f.errors.generic);
    } finally {
      setBusy(false);
    }
  }

  // Keyboard: v / e / f choose the decision, Enter saves. Not while typing, not with a modifier.
  useEffect(() => {
    if (!canDecide) return;
    function onKey(e: KeyboardEvent) {
      const k = shortcutKey(e);
      if (!k) return;
      if (KEYS[k]) {
        e.preventDefault();
        setDecision(KEYS[k]);
      } else if (k === "Enter" && decision) {
        e.preventDefault();
        void submit();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
    // submit reads the current form state, so it is re-bound with it
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [canDecide, decision, fixAction, comment, busy, editingFix, drafts.length]);

  function proposalChanged(p: Proposal) {
    onChanged({ ...finding, proposals: finding.proposals.map((x) => (x.id === p.id ? p : x)) });
  }

  const ruleName = pick(lang, finding.rule_name_en ?? finding.rule_code, finding.rule_name_ar ?? finding.rule_code);
  const odoo = odooRecordUrl(ODOO_URL, finding.res_model, finding.res_id);
  const primary = !decision ? f.saveDecision : withFix ? (approving ? f.saveApprove : f.saveReject) : f.saveDecision;
  const seen = finding.seen_by;

  return (
    <article className="card detail" aria-live="polite">
      <button type="button" className="btn-quiet detail-back" onClick={onBack}>← {f.back}</button>
      <div className="detail-head">
        <span className={`pill sev-${finding.severity}`}>{f.severity[finding.severity]}</span>
        {finding.status === "resolved" && <span className="pill state-approved">{f.state.resolved}</span>}
      </div>
      <h2>{pick(lang, finding.title_en, finding.title_ar)}</h2>

      <p className="muted small seen" data-testid="seen">
        {seen.length === 0
          ? f.seenNobody
          : `${f.seenBy}: ${seen.slice(0, 3).map((s) => `${s.me ? t.admin.you : s.name} · ${formatDateTime(s.at, lang)}`).join(lang === "ar" ? "، " : ", ")}${seen.length > 3 ? ` ${fill(f.seenMore, { n: seen.length - 3 })}` : ""}`}
      </p>

      <dl className="facts">
        <div><dt>{f.score}</dt><dd dir="ltr">{finding.score} / 100</dd></div>
        <div>
          <dt>{f.reference}</dt>
          <dd>
            <span className="record">
              {odoo ? <a href={odoo} target="_blank" rel="noopener noreferrer" dir="ltr" title={f.openInOdoo}>{finding.reference} ↗</a> : <span dir="ltr">{finding.reference}</span>}
              <CopyButton text={finding.reference} />
            </span>
          </dd>
        </div>
        <div>
          <dt>{f.check}</dt>
          <dd><Link href={`/rules#rule-${finding.rule_code}`}>{ruleName}</Link> · <span className="muted">{f.layers[finding.layer]}</span></dd>
        </div>
        <div><dt>{f.detected}</dt><dd dir="ltr">{formatDateTime(finding.created_at, lang)}</dd></div>
      </dl>

      <h3>{f.why}</h3>
      <p>{pick(lang, finding.explanation_en, finding.explanation_ar)}</p>

      {finding.evidence.length > 0 && (
        <>
          <h3>{f.evidence}</h3>
          <dl className="facts">
            {finding.evidence.map((e, i) => (
              <div key={i}>
                <dt>{pick(lang, e.label_en, e.label_ar)}</dt>
                <dd dir={e.kind === "amount" ? "ltr" : undefined} className={e.kind === "amount" ? "num-inline" : undefined}>
                  {e.kind === "amount" ? formatMoney(e.value, e.currency ?? finding.currency, lang) : e.value}
                </dd>
              </div>
            ))}
          </dl>
        </>
      )}

      <MakeMission key={finding.id} draft={{ title: titleFrom(`${pick(lang, finding.title_en, finding.title_ar)}: ${finding.reference}`), source: "finding", finding_id: finding.id, reference: finding.reference }} />

      {finding.status === "resolved" && finding.decision && (
        <div className="decided">
          <strong>{f.decidedAs}: {f.review.decisions[finding.decision]}</strong>
          {finding.decided_by_name && <span> {f.decidedBy} {finding.decided_by_name}</span>}
          {finding.decision_comment && <p className="muted">{finding.decision_comment}</p>}
        </div>
      )}

      {canDecide ? (
        <form onSubmit={(e) => { e.preventDefault(); void submit(); }} className="decision-form">
          <h3>{f.stepDecision}</h3>
          <div className="choices" role="radiogroup" aria-label={f.stepDecision}>
            {DECISIONS.map((d) => (
              <label key={d} className={`choice choice-${d}`} data-checked={decision === d}>
                <input type="radio" name="decision" value={d} checked={decision === d} onChange={() => setDecision(d)} />
                <strong>{f.review.decisions[d]}</strong>
                <small>{f.review.help[d]}</small>
              </label>
            ))}
          </div>

          <h3>{f.stepFix}</h3>
          {!decision && <p className="muted">{f.pickDecision}</p>}
          {decision === "valid" && <p className="muted">{f.noFixNeeded}</p>}
          {(decision === "error" || decision === "fraud") && drafts.length === 0 && <p className="muted">{f.noFixProposed}</p>}
          {(decision === "error" || decision === "fraud") && drafts.length > 0 && (
            <>
              {drafts.map((p) => (
                <ProposalCard key={p.id + p.summary} proposal={p} currency={finding.currency} canEdit={canApprove} standalone={false}
                  onChanged={proposalChanged} onEditingChange={setEditingFix} />
              ))}
              {canApprove && (
                <fieldset className="fix-action" disabled={editingFix}>
                  <legend>{f.fixAction}</legend>
                  <label className="check">
                    <input type="radio" name="fix" checked={fixAction === "approve"} disabled={fixUnbalanced} onChange={() => setFixAction("approve")} />
                    {f.fixApprove}
                  </label>
                  <label className="check">
                    <input type="radio" name="fix" checked={fixAction === "reject"} onChange={() => setFixAction("reject")} />
                    {f.fixReject}
                  </label>
                  {fixUnbalanced && <p className="error small">{f.fixNotBalancedHint}</p>}
                </fieldset>
              )}
              <p className="muted small">{f.proposals.notSent}</p>
            </>
          )}

          <label className="field">
            <span>{f.review.comment}</span>
            <textarea rows={2} value={comment} onChange={(e) => setComment(e.target.value)} maxLength={2000} />
          </label>
          {error && <p className="error" role="alert">{error}</p>}
          <div className="row">
            <button className="btn" type="submit" disabled={busy || !decision || editingFix} aria-describedby="submit-help">
              {busy ? f.review.saving : primary}
            </button>
            <span id="submit-help" className="muted small">{!decision ? f.unsavedHelp : editingFix ? f.saveEditFirst : ""}</span>
          </div>
        </form>
      ) : (
        <>
          <h3>{f.proposals.title}</h3>
          {finding.proposals.length === 0 ? (
            <p className="muted">{f.proposals.none}</p>
          ) : (
            finding.proposals.map((p) => (
              <ProposalCard key={p.id + p.state + p.summary} proposal={p} currency={finding.currency} canEdit={false}
                standalone={canApprove && !open && p.state === "draft"} onChanged={proposalChanged} />
            ))
          )}
          {error && <p className="error" role="alert">{error}</p>}
        </>
      )}
    </article>
  );
}
