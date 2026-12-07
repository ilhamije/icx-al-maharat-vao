"use client";

import { useCallback, useEffect, useState } from "react";
import { usePolling } from "@/lib/polling";
import { apiFetch } from "@/lib/api";
import { fill } from "@/lib/findings";
import { useI18n } from "@/lib/i18n/provider";
import { canRequest, formatTime, hasFullLoad, mismatchText, orderedChecks, workerView, type SyncStatus } from "@/lib/sync";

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

  if (failed) return <p role="alert">{s.failedLoad}</p>;
  if (!data) return <p className="muted">{t.shell.loading}</p>;
  const f = data.freshness;
  const checks = orderedChecks(data.proof);
  const view = workerView(data.worker);
  const proofMark = (ok: boolean | null) => (ok === null ? s.proofNo : ok ? s.proofOk : s.proofBad);

  return (
    <>
      <section className="card" aria-labelledby="sync-state">
        <h2 id="sync-state">{s.title}</h2>
        <p>
          {s.state}: <strong className={f.state === "ok" ? "ok" : f.state === "stale" ? "error" : undefined}>{s.states[f.state]}</strong>
        </p>
        {f.data_time && <p className="muted">{s.dataTime}: <span dir="ltr">{formatTime(f.data_time, lang)}</span></p>}
        {f.stale_since && <p className="muted">{s.staleSince}: <span dir="ltr">{formatTime(f.stale_since, lang)}</span></p>}
        {f.last_run_at && (
          <p className="muted">
            {s.lastRun}: <span dir="ltr">{formatTime(f.last_run_at, lang)}</span> ({f.last_run_status})
          </p>
        )}
        <p className={data.enabled ? "muted" : "error"}>{data.enabled ? s.switchOn : s.switchOff}</p>
      </section>

      <section className="card" aria-labelledby="sync-worker">
        <h2 id="sync-worker">{s.workerTitle}</h2>
        <p className={view === "silent" || view === "never" || view === "unconfigured" ? "error" : "muted"}>{s.worker[view]}</p>
        {data.worker.seen_at && <p className="muted">{fill(s.workerSeen, { time: formatTime(data.worker.seen_at, lang) })}</p>}
        {data.request && (
          <p>{fill(s.requestWaiting, { kind: (s.kinds as Record<string, string>)[data.request.kind] ?? data.request.kind, time: formatTime(data.request.at, lang) })}</p>
        )}
        <div className="row">
          <button className="btn" type="button" disabled={busy || !canRequest(data)} onClick={() => request("full")}>{s.syncFull}</button>
          <button className="btn btn-quiet" type="button" disabled={busy || !canRequest(data) || !hasFullLoad(data.runs)} onClick={() => request("light")}>{s.syncLight}</button>
        </div>
        <p className="muted">{s.syncHelp}</p>
        {note && <p role="status">{note}</p>}
      </section>

      <section className="card" aria-labelledby="sync-proof">
        <h2 id="sync-proof">{s.proofTitle}</h2>
        {!data.proof && <p className="muted">{s.proofNone}</p>}
        {data.proof && (
          <>
            <p className="muted" dir="auto">
              {fill(s.proofAt, {
                time: formatTime(data.proof.checked_at ?? null, lang),
                level: data.proof.level ?? "",
                attempts: data.proof.attempts ?? 1,
              })}
            </p>
            <ul style={{ listStyle: "none", padding: 0, margin: 0 }}>
              {checks.map(([name, c]) => (
                <li key={name} style={{ marginBlockEnd: ".8rem" }}>
                  <strong>{(s.checks as Record<string, string>)[name] ?? name}</strong>:{" "}
                  <span className={c.ok ? "ok" : "error"}>{c.ok ? s.passed : fill(s.failed, { n: c.n })}</span>
                  {c.mismatches.length > 0 && (
                    <ul style={{ margin: ".3rem 0 0", paddingInlineStart: "1.2rem" }}>
                      {c.mismatches.map((m, i) => (
                        <li key={i} dir="ltr" style={{ overflowWrap: "anywhere" }}>{mismatchText(m)}</li>
                      ))}
                      {c.n > c.mismatches.length && <li className="muted">… {c.n - c.mismatches.length}</li>}
                    </ul>
                  )}
                </li>
              ))}
            </ul>
          </>
        )}
      </section>

      <section className="card" aria-labelledby="sync-errors">
        <h2 id="sync-errors">{s.errorsTitle}</h2>
        {data.errors.length === 0 ? (
          <p className="muted">{s.errorsNone}</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>{s.model}</th><th>{s.sourceId}</th><th>{s.reason}</th><th>{s.started}</th></tr>
              </thead>
              <tbody>
                {data.errors.map((e) => (
                  <tr key={e.id}>
                    <td dir="ltr">{e.model}</td>
                    <td dir="ltr">{e.source_id}</td>
                    <td dir="ltr" style={{ overflowWrap: "anywhere" }}>{e.reason}</td>
                    <td dir="ltr">{formatTime(e.at, lang)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card" aria-labelledby="sync-runs">
        <h2 id="sync-runs">{s.runsTitle}</h2>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>{s.started}</th><th>{s.kind}</th><th>{s.status}</th><th>{s.created}</th><th>{s.updated}</th>
                <th>{s.errors}</th><th>{s.proof}</th>
              </tr>
            </thead>
            <tbody>
              {data.runs.map((r) => (
                <tr key={r.id}>
                  <td dir="ltr">{formatTime(r.started_at, lang)}</td>
                  <td dir="ltr">{(s.kinds as Record<string, string>)[r.kind] ?? r.kind}</td>
                  <td dir="ltr" title={r.failure ?? undefined}>{r.status}</td>
                  <td dir="ltr">{r.created}</td>
                  <td dir="ltr">{r.updated}</td>
                  <td dir="ltr">{r.errors}</td>
                  <td className={r.proof_ok === false ? "error" : r.proof_ok ? "ok" : undefined}>{proofMark(r.proof_ok)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="card" aria-labelledby="sync-cursors">
        <h2 id="sync-cursors">{s.cursorsTitle}</h2>
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>{s.model}</th><th>{s.upTo}</th></tr>
            </thead>
            <tbody>
              {data.cursors.map((c) => (
                <tr key={c.model}>
                  <td dir="ltr">{c.model}</td>
                  <td dir="ltr">{c.write_date ?? ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
