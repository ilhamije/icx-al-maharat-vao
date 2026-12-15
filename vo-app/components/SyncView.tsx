"use client";

import { useCallback, useState } from "react";
import { usePolling } from "@/lib/polling";
import { apiFetch } from "@/lib/api";
import { fill } from "@/lib/findings";
import { useI18n } from "@/lib/i18n/provider";
import { canRequest, formatTime, hasFullLoad, mismatchText, orderedChecks, workerView, type Freshness, type SyncStatus, type WorkerView } from "@/lib/sync";

type Tone = "ok" | "warn" | "bad" | "muted";
const STATE_TONE: Record<Freshness["state"], Tone> = { ok: "ok", stale: "bad", unproven: "warn", no_data: "muted" };
const WORKER_TONE: Record<WorkerView, Tone> = { running: "ok", idle: "ok", disabled: "warn", never: "bad", unconfigured: "bad", silent: "bad" };
// Times are not forced left-to-right: they carry the country names in the page language (lib/format.ts).
const RUN_TONE: Record<string, Tone> = { ok: "ok", partial: "warn", failed: "bad", running: "muted" };

// Sync status (restyled 2026-12-14 in the look of the design handoff's S23, "Odoo monitor"): four tiles say at a glance whether the copy of
// the books matches Odoo, whether the worker is alive, how the latest check went and how many records could not be copied; the cards below
// hold the detail. Same data and the same two buttons as before (GET /sync/status, POST /sync/now).
export function SyncView() {
  const { t, lang } = useI18n();
  const s = t.sync;
  const [data, setData] = useState<SyncStatus | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  const load = useCallback(async (): Promise<boolean> => {
    try {
      const r = await apiFetch("/sync/status");
      if (!r.ok) throw new Error(String(r.status));
      setData((await r.json()) as SyncStatus);
      setFailed(false);
      return true;
    } catch {
      setFailed(true);
      return false;
    }
  }, []);

  // the worker's state and a waiting request change without any click
  usePolling(load, 15000);

  async function request(kind: "light" | "full") {
    setBusy(true);
    setNote(null);
    try {
      const r = await apiFetch("/sync/now", { method: "POST", body: JSON.stringify({ kind }) });
      if (r.ok) setNote(s.requestSent);
      else if (r.status === 409) setNote(fill(s.requestRefused, { why: ((await r.json()) as { detail?: string }).detail ?? "" }));
      else setNote(s.requestFailed);
    } catch {
      setNote(s.requestFailed);
    }
    setBusy(false);
    load();
  }

  const head = (
    <header className="ib-head">
      <div className="ib-head-text">
        <h1 className="ib-title">{t.nav.sync}</h1>
        <p className="ib-sub">{s.title}</p>
      </div>
      {data && <span className={`pill ct-tone-${STATE_TONE[data.freshness.state]}`}>{s.states[data.freshness.state]}</span>}
    </header>
  );

  if (failed && !data) return <div className="ib">{head}<p className="error" role="alert">{s.failedLoad}</p></div>;
  if (!data) return <div className="ib">{head}<p className="muted" role="status">{t.shell.loading}</p></div>;

  const f = data.freshness;
  const checks = orderedChecks(data.proof);
  const passed = checks.filter(([, c]) => c.ok).length;
  const view = workerView(data.worker);
  const proofTone: Tone = !data.proof || data.proof.ok === null ? "muted" : data.proof.ok ? "ok" : "bad";
  const kind = (k: string) => (s.kinds as Record<string, string>)[k] ?? k;
  const runStatus = (st: string) => (s.runStatus as Record<string, string>)[st] ?? st;
  const proofMark = (ok: boolean | null) => (ok === null ? s.proofNo : ok ? s.proofOk : s.proofBad);

  return (
    <div className="ib sy">
      {head}
      {failed && <p className="error" role="alert">{s.failedLoad}</p>}

      <div className="of-kcards">
        <div className={`card of-kcard rc-k ct-tone-${STATE_TONE[f.state]}`}>
          <span className="of-k-label">{s.state}</span>
          <span className="sy-k-fig">{s.states[f.state]}</span>
          {f.data_time && <span className="of-k-delta">{s.dataTime}: <span>{formatTime(f.data_time, lang)}</span></span>}
          {f.stale_since && <span className="of-k-delta">{s.staleSince}: <span>{formatTime(f.stale_since, lang)}</span></span>}
        </div>
        <div className={`card of-kcard rc-k ct-tone-${WORKER_TONE[view]}`}>
          <span className="of-k-label">{s.workerTitle}</span>
          <span className="sy-k-fig">{s.workerShort[view]}</span>
          {data.worker.seen_at && <span className="of-k-delta">{fill(s.workerSeen, { time: formatTime(data.worker.seen_at, lang) })}</span>}
        </div>
        <div className={`card of-kcard rc-k ct-tone-${proofTone}`}>
          <span className="of-k-label">{s.proofTitle}</span>
          <span className="sy-k-fig">{data.proof ? fill(s.checksPassed, { passed, total: checks.length }) : s.proofNone}</span>
          {data.proof?.checked_at && <span className="of-k-delta" dir="auto">{formatTime(data.proof.checked_at, lang)}</span>}
        </div>
        <div className={`card of-kcard rc-k ct-tone-${data.open_errors > 0 ? "bad" : "ok"}`}>
          <span className="of-k-label">{s.errorsTitle}</span>
          <span className="sy-k-fig num" dir="ltr">{data.open_errors}</span>
          <span className={`of-k-delta${data.enabled ? "" : " of-k-bad"}`}>{data.enabled ? s.switchOn : s.switchOff}</span>
        </div>
      </div>

      <div className="sy-grid">
        <section className="card ib-card" aria-labelledby="sync-worker">
          <div className="ib-rowh"><h2 id="sync-worker">{s.workerTitle}</h2></div>
          <p className={WORKER_TONE[view] === "bad" ? "error" : "muted"}>{s.worker[view]}</p>
          {f.last_run_at && (
            <p className="muted">
              {s.lastRun}: <span>{formatTime(f.last_run_at, lang)}</span>
              {f.last_run_status && <> · <span className={`pill ct-tone-${RUN_TONE[f.last_run_status] ?? "muted"}`}>{runStatus(f.last_run_status)}</span></>}
            </p>
          )}
          {data.request && <p role="status">{fill(s.requestWaiting, { kind: kind(data.request.kind), time: formatTime(data.request.at, lang) })}</p>}
          <div className="row">
            <button className="btn" type="button" disabled={busy || !canRequest(data)} onClick={() => request("full")}>{s.syncFull}</button>
            <button className="btn btn-quiet" type="button" disabled={busy || !canRequest(data) || !hasFullLoad(data.runs)} onClick={() => request("light")}>{s.syncLight}</button>
          </div>
          <p className="muted sy-help">{s.syncHelp}</p>
          {note && <p role="status">{note}</p>}
        </section>

        <section className="card ib-card" aria-labelledby="sync-proof">
          <div className="ib-rowh"><h2 id="sync-proof">{s.proofTitle}</h2></div>
          {!data.proof ? <p className="muted">{s.proofNone}</p> : (
            <>
              <p className="muted sy-help" dir="auto">
                {fill(s.proofAt, { time: formatTime(data.proof.checked_at ?? null, lang), level: data.proof.level ?? "", attempts: data.proof.attempts ?? 1 })}
              </p>
              <ul className="sy-checks">
                {checks.map(([name, c]) => (
                  <li key={name}>
                    <div className="sy-check">
                      <span>{(s.checks as Record<string, string>)[name] ?? name}</span>
                      <span className={`pill ct-tone-${c.ok ? "ok" : "bad"}`}>{c.ok ? s.passed : fill(s.failed, { n: c.n })}</span>
                    </div>
                    {c.mismatches.length > 0 && (
                      <ul className="sy-mismatch">
                        {c.mismatches.map((m, i) => <li key={i} dir="ltr">{mismatchText(m)}</li>)}
                        {c.n > c.mismatches.length && <li className="muted">… {c.n - c.mismatches.length}</li>}
                      </ul>
                    )}
                  </li>
                ))}
              </ul>
            </>
          )}
        </section>
      </div>

      <section className="card ib-card" aria-labelledby="sync-errors">
        <div className="ib-rowh"><h2 id="sync-errors">{s.errorsTitle}</h2></div>
        {data.errors.length === 0 ? <p className="muted">{s.errorsNone}</p> : (
          <div className="table-wrap">
            <table className="rc-table">
              <thead>
                <tr><th>{s.model}</th><th>{s.sourceId}</th><th>{s.reason}</th><th>{s.started}</th></tr>
              </thead>
              <tbody>
                {data.errors.map((e) => (
                  <tr key={e.id}>
                    <td dir="ltr" className="sy-mono">{e.model}</td>
                    <td dir="ltr" className="rc-n">{e.source_id}</td>
                    <td dir="ltr" className="sy-wrap">{e.reason}</td>
                    <td>{formatTime(e.at, lang)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card ib-card" aria-labelledby="sync-runs">
        <div className="ib-rowh"><h2 id="sync-runs">{s.runsTitle}</h2></div>
        <div className="table-wrap">
          <table className="rc-table">
            <thead>
              <tr>
                <th>{s.started}</th><th>{s.kind}</th><th>{s.status}</th><th className="rc-n">{s.created}</th><th className="rc-n">{s.updated}</th>
                <th className="rc-n">{s.errors}</th><th>{s.proof}</th>
              </tr>
            </thead>
            <tbody>
              {data.runs.map((r) => (
                <tr key={r.id}>
                  <td>{formatTime(r.started_at, lang)}</td>
                  <td>{kind(r.kind)}</td>
                  <td title={r.failure ?? undefined}><span className={`pill ct-tone-${RUN_TONE[r.status] ?? "muted"}`}>{runStatus(r.status)}</span></td>
                  <td className="rc-n num" dir="ltr">{r.created}</td>
                  <td className="rc-n num" dir="ltr">{r.updated}</td>
                  <td className={`rc-n num${r.errors > 0 ? " error" : ""}`} dir="ltr">{r.errors}</td>
                  <td>{r.proof_ok === null ? <span className="muted">{proofMark(null)}</span> : <span className={`pill ct-tone-${r.proof_ok ? "ok" : "bad"}`}>{proofMark(r.proof_ok)}</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="card ib-card" aria-labelledby="sync-cursors">
        <div className="ib-rowh"><h2 id="sync-cursors">{s.cursorsTitle}</h2></div>
        <div className="table-wrap">
          <table className="rc-table">
            <thead>
              <tr><th>{s.model}</th><th>{s.upTo}</th></tr>
            </thead>
            <tbody>
              {data.cursors.map((c) => (
                <tr key={c.model}>
                  <td dir="ltr" className="sy-mono">{c.model}</td>
                  <td dir="ltr">{c.write_date ?? ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
