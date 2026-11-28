"use client";

import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { barPercent, detailText, eventLabel, type AuditLog, type AuditSummary } from "@/lib/audit";
import { fill } from "@/lib/findings";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";

const PAGE = 50;
const DAYS = 30;

function Bars({ rows, label }: { rows: { key: string; count: number }[]; label: (k: string) => string }) {
  const max = Math.max(0, ...rows.map((r) => r.count));
  return (
    <ul style={{ listStyle: "none", padding: 0, margin: 0 }}>
      {rows.map((r) => (
        <li key={r.key} style={{ display: "grid", gridTemplateColumns: "minmax(110px, 1fr) 3fr 3rem", gap: ".6rem", alignItems: "center", marginBlockEnd: ".3rem" }}>
          <span dir="auto">{label(r.key)}</span>
          <span style={{ background: "var(--accent-bg)", borderRadius: 4, height: 10 }} aria-hidden="true">
            <span style={{ display: "block", height: "100%", width: `${barPercent(r.count, max)}%`, background: "var(--brand)", borderRadius: 4 }} />
          </span>
          <span dir="ltr" style={{ textAlign: "end" }}>{r.count}</span>
        </li>
      ))}
    </ul>
  );
}

export function AuditView() {
  const { t } = useI18n();
  const { me } = useAuth();
  const a = t.audit;
  const full = !!me?.capabilities.includes("read_audit_log");
  const [summary, setSummary] = useState<AuditSummary | null>(null);
  const [summaryFailed, setSummaryFailed] = useState(false);
  const [log, setLog] = useState<AuditLog | null>(null);
  const [failed, setFailed] = useState(false);
  const [limit, setLimit] = useState(PAGE);
  // `draft` is what the inputs show; `applied` is what the list uses, so typing does not fire requests.
  const [draft, setDraft] = useState({ event: "", email: "", since: "", until: "" });
  const [applied, setApplied] = useState(draft);

  const label = useCallback((k: string) => eventLabel(a.events, k), [a.events]);

  useEffect(() => {
    let live = true;
    apiFetch(`/audit-log/summary?days=${DAYS}`)
      .then(async (r) => {
        if (!r.ok) throw new Error(String(r.status));
        return (await r.json()) as AuditSummary;
      })
      .then((d) => live && setSummary(d))
      .catch(() => live && setSummaryFailed(true));
    return () => {
      live = false;
    };
  }, []);

  useEffect(() => {
    if (!full) return;
    let live = true;
    const qs = new URLSearchParams({ limit: String(limit) });
    for (const [k, v] of Object.entries(applied)) if (v.trim()) qs.set(k, v.trim());
    apiFetch(`/audit-log?${qs}`)
      .then(async (r) => {
        if (!r.ok) throw new Error(String(r.status));
        return (await r.json()) as AuditLog;
      })
      .then((d) => {
        if (!live) return;
        setLog(d);
        setFailed(false);
      })
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
    };
  }, [full, applied, limit]);

  const dayLabel = (k: string) => k.slice(5); // MM-DD

  return (
    <>
      <section className="card" aria-labelledby="sum-title">
        <h2 id="sum-title">{fill(a.summaryTitle, { days: DAYS })}</h2>
        {!full && <p className="muted">{a.summaryOnly}</p>}
        {summaryFailed && <p role="alert">{a.failed}</p>}
        {summary && (
          <>
            <p className="muted">{fill(a.total, { n: summary.total })}</p>
            <h3>{a.byEvent}</h3>
            <Bars rows={summary.by_event} label={label} />
            <h3>{a.byDay}</h3>
            <Bars rows={summary.by_day} label={dayLabel} />
          </>
        )}
      </section>

      {full && (
        <section className="card" aria-labelledby="log-title">
          <h2 id="log-title">{a.logTitle}</h2>
          <form
            className="row"
            onSubmit={(e) => {
              e.preventDefault();
              setLimit(PAGE);
              setApplied(draft);
            }}
          >
            <label className="field">
              <span>{a.filterEvent}</span>
              <select value={draft.event} onChange={(e) => setDraft({ ...draft, event: e.target.value })}>
                <option value="">{a.anyEvent}</option>
                {(log?.events ?? []).map((ev) => (
                  <option key={ev} value={ev}>{label(ev)}</option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>{a.filterEmail}</span>
              <input dir="ltr" value={draft.email} onChange={(e) => setDraft({ ...draft, email: e.target.value })} />
            </label>
            <label className="field">
              <span>{a.since}</span>
              <input type="date" value={draft.since} onChange={(e) => setDraft({ ...draft, since: e.target.value })} />
            </label>
            <label className="field">
              <span>{a.until}</span>
              <input type="date" value={draft.until} onChange={(e) => setDraft({ ...draft, until: e.target.value })} />
            </label>
            <button className="btn" type="submit">{a.apply}</button>
            <button
              className="btn btn-quiet"
              type="button"
              onClick={() => {
                const empty = { event: "", email: "", since: "", until: "" };
                setDraft(empty);
                setLimit(PAGE);
                setApplied(empty);
              }}
            >
              {a.clear}
            </button>
          </form>

          {failed && <p role="alert">{a.failed}</p>}
          {log && log.items.length === 0 && <p className="muted">{a.empty}</p>}
          {log && log.items.length > 0 && (
            <>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>{a.time}</th>
                      <th>{a.event}</th>
                      <th>{a.user}</th>
                      <th>{a.address}</th>
                      <th>{a.detail}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {log.items.map((r) => (
                      <tr key={r.id}>
                        <td dir="ltr">{new Date(r.at).toLocaleString("en-GB", { hour12: false })}</td>
                        <td>{label(r.event)}</td>
                        <td dir="ltr">{r.email ?? a.system}</td>
                        <td dir="ltr">{r.ip ?? ""}</td>
                        <td dir="ltr" style={{ overflowWrap: "anywhere" }}>{detailText(r.detail)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="muted">{fill(a.showing, { shown: log.items.length, total: log.total })}</p>
              {log.items.length < log.total && (
                <button className="btn btn-quiet" onClick={() => setLimit((l) => l + PAGE)}>{a.loadMore}</button>
              )}
            </>
          )}
        </section>
      )}
    </>
  );
}
