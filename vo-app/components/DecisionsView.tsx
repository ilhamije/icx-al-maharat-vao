"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { DecisionForm } from "@/components/DecisionForm";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { DECISIONS_EVENT, NO_FILTERS, decisionNo, filterDecisions, type Decision, type Filters, type Log, type Show } from "@/lib/decisions";
import { fill } from "@/lib/findings";
import { formatDate, formatDateTime } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { missionNo } from "@/lib/missions";

const SHOWS: readonly Show[] = ["holding", "standing", "withdrawn", "all"];

// The decision log (the scope's S06, "who decided what, when", 2026-12-19): what was decided, by whom, on which day, the standing rules,
// and the decisions withdrawn (with who withdrew them and why). Read by everybody who sees missions; recorded by those who work them.
export function DecisionsView() {
  const { t, lang } = useI18n();
  const d = t.decisions;
  const { me } = useAuth();
  const canWork = me?.capabilities.includes("work_missions") ?? false;
  const [log, setLog] = useState<Log | null>(null);
  const [failed, setFailed] = useState(false);
  const [f, setF] = useState<Filters>(NO_FILTERS);
  const [creating, setCreating] = useState(false);
  const [withdrawing, setWithdrawing] = useState<number | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [actFailed, setActFailed] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const r = await apiFetch("/decisions");
      if (!r.ok) throw new Error(String(r.status));
      setLog((await r.json()) as Log);
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, []);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    const on = () => void load();
    window.addEventListener(DECISIONS_EVENT, on);
    return () => window.removeEventListener(DECISIONS_EVENT, on);
  }, [load]);

  async function withdraw(e: React.FormEvent, id: number) {
    e.preventDefault();
    setBusy(true);
    setActFailed(null);
    try {
      const r = await apiFetch(`/decisions/${id}/withdraw`, { method: "POST", body: JSON.stringify({ reason }) });
      if (!r.ok && r.status !== 409) throw new Error(String(r.status)); // 409: someone withdrew it meanwhile; the reload shows theirs
      setWithdrawing(null);
      setReason("");
      await load();
    } catch {
      setActFailed(d.withdrawFailed);
    }
    setBusy(false);
  }

  if (!log) {
    return failed ? <p className="error" role="alert">{d.loadFailed}</p> : <p className="muted">{t.shell.loading}</p>;
  }
  const shown = filterDecisions(log.items, f);
  const holding = log.items.filter((x) => !x.withdrawn);
  const counts = { holding: holding.length, standing: holding.filter((x) => x.standing).length, withdrawn: log.items.length - holding.length };
  const day = (iso: string) => formatDate(iso, lang, "UTC"); // a plain date (YYYY-MM-DD) is midnight UTC: read it there

  const item = (x: Decision) => (
    <li key={x.id} className="dl-item" data-withdrawn={x.withdrawn ? "true" : undefined}>
      <div className="dl-top">
        <bdi dir="ltr" className="num muted">{decisionNo(x.id)}</bdi>
        {x.standing && <span className="pill sev-low">{d.standing}</span>}
        {x.withdrawn && <span className="pill sev-high">{d.withdrawn}</span>}
        <span className="dl-when"><b>{x.decided_by.name}</b> · <bdi dir="ltr" className="num">{day(x.decided_on)}</bdi></span>
      </div>
      <p className="dl-text"><span dir="auto">{x.text}</span></p>
      {(x.context || x.mission || x.message) && (
        <p className="small dl-links">
          {x.context && <span dir="auto">{x.context}</span>}
          {x.mission && <Link className="link" href={`/missions?m=${x.mission.id}`}><bdi dir="ltr">{missionNo(x.mission.id)}</bdi> · <bdi>{x.mission.title}</bdi></Link>}
          {x.message && <Link className="link" href={`/messenger?c=${x.message.conversation_id}`}>{d.openMessage}</Link>}
        </p>
      )}
      <p className="muted small">{fill(d.recorded, { name: x.recorded_by })} · <span title={formatDateTime(x.recorded_at, lang)}>{formatDate(x.recorded_at, lang)}</span></p>
      {x.withdrawn && (
        <p className="small dl-withdrawn">
          {fill(d.withdrawnBy, { name: x.withdrawn.by, date: formatDate(x.withdrawn.at, lang) })} <span dir="auto">{x.withdrawn.reason}</span>
        </p>
      )}
      {canWork && !x.withdrawn && (withdrawing === x.id ? (
        <form className="dl-withdraw" onSubmit={(e) => void withdraw(e, x.id)}>
          <label className="field grow">
            <span>{d.reason}</span>
            <input required autoFocus maxLength={500} value={reason} dir="auto" placeholder={d.reasonHint} onChange={(e) => setReason(e.target.value)} />
          </label>
          <button type="submit" className="btn" disabled={busy || !reason.trim()}>{d.withdraw}</button>
          <button type="button" className="btn btn-quiet" onClick={() => { setWithdrawing(null); setReason(""); setActFailed(null); }}>{d.cancel}</button>
          {actFailed && <p className="error" role="alert">{actFailed}</p>}
        </form>
      ) : (
        <button type="button" className="btn btn-quiet dl-withdraw-btn" onClick={() => { setWithdrawing(x.id); setReason(""); setActFailed(null); }}>{d.withdrawButton}</button>
      ))}
    </li>
  );

  return (
    <>
      <div className="page-head">
        <div>
          <h1>{d.title}</h1>
          <p className="muted ms-sub">{d.sub}</p>
        </div>
        {canWork && <button type="button" className="btn" onClick={() => setCreating(true)}>{d.newButton}</button>}
      </div>

      <ul className="ms-tally">
        {(["holding", "standing", "withdrawn"] as const).map((k) => <li key={k}><b className="num">{counts[k]}</b><span>{d.tally[k]}</span></li>)}
      </ul>

      <div className="filters ms-filters">
        <div className="chips" role="group" aria-label={d.showLabel}>
          {SHOWS.map((s) => <button key={s} type="button" className="chip" aria-pressed={f.show === s} onClick={() => setF({ ...f, show: s })}>{d.show[s]}</button>)}
        </div>
        <label className="field grow"><span className="sr-only">{d.search}</span><input type="search" value={f.q} placeholder={d.search} maxLength={200} onChange={(e) => setF({ ...f, q: e.target.value })} /></label>
        <label className="inline-field"><span>{d.by}</span>
          <select value={f.by} onChange={(e) => setF({ ...f, by: e.target.value })}>
            <option value="">{d.anyone}</option>
            {/* everybody named in the log, those who have left included, then the rest of the people */}
            {[...new Map([...log.items.map((x) => x.decided_by), ...log.people].map((p) => [p.id, p])).values()].map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </label>
      </div>

      {failed && <p className="error" role="alert">{d.loadFailed}</p>}
      {log.truncated && <p className="muted small">{fill(d.truncated, { n: log.items.length })}</p>}

      {log.items.length === 0 ? (
        <div className="empty"><p>{canWork ? d.empty : d.emptyReader}</p></div>
      ) : shown.length === 0 ? (
        <div className="empty"><p>{d.noMatch}</p><button type="button" className="btn btn-quiet" onClick={() => setF(NO_FILTERS)}>{d.clear}</button></div>
      ) : (
        <ul className="finding-rows dl-list">{shown.map(item)}</ul>
      )}

      {creating && <DecisionForm people={log.people} today={log.today} onClose={() => setCreating(false)} onSaved={() => { setCreating(false); void load(); }} />}
    </>
  );
}
