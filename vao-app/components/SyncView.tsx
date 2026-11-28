"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { fill } from "@/lib/findings";
import { useI18n } from "@/lib/i18n/provider";
import { formatTime, mismatchText, orderedChecks, type SyncStatus } from "@/lib/sync";

export function SyncView() {
  const { t } = useI18n();
  const s = t.sync;
  const [data, setData] = useState<SyncStatus | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let live = true;
    apiFetch("/sync/status")
      .then(async (r) => {
        if (!r.ok) throw new Error(String(r.status));
        return (await r.json()) as SyncStatus;
      })
      .then((d) => live && setData(d))
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
    };
  }, []);

  if (failed) return <p role="alert">{s.failedLoad}</p>;
  if (!data) return <p className="muted">{t.shell.loading}</p>;
  const f = data.freshness;
  const checks = orderedChecks(data.proof);
  const proofMark = (ok: boolean | null) => (ok === null ? s.proofNo : ok ? s.proofOk : s.proofBad);

  return (
    <>
      <section className="card" aria-labelledby="sync-state">
        <h2 id="sync-state">{s.title}</h2>
        <p>
          {s.state}: <strong className={f.state === "ok" ? "ok" : f.state === "stale" ? "error" : undefined}>{s.states[f.state]}</strong>
        </p>
        {f.data_time && <p className="muted">{s.dataTime}: <span dir="ltr">{formatTime(f.data_time)}</span></p>}
        {f.stale_since && <p className="muted">{s.staleSince}: <span dir="ltr">{formatTime(f.stale_since)}</span></p>}
        {f.last_run_at && (
          <p className="muted">
            {s.lastRun}: <span dir="ltr">{formatTime(f.last_run_at)}</span> ({f.last_run_status})
          </p>
        )}
        <p className={data.enabled ? "muted" : "error"}>{data.enabled ? s.switchOn : s.switchOff}</p>
      </section>

      <section className="card" aria-labelledby="sync-proof">
        <h2 id="sync-proof">{s.proofTitle}</h2>
        {!data.proof && <p className="muted">{s.proofNone}</p>}
        {data.proof && (
          <>
            <p className="muted" dir="auto">
              {fill(s.proofAt, {
                time: formatTime(data.proof.checked_at ?? null),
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
                    <td dir="ltr">{formatTime(e.at)}</td>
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
                  <td dir="ltr">{formatTime(r.started_at)}</td>
                  <td dir="ltr">{r.kind}</td>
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
