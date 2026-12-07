"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { apiFetch } from "@/lib/api";
import { barPercent, detailText, eventLabel, pageCount, sparkBars, type AuditLog, type AuditSummary } from "@/lib/audit";
import { fill } from "@/lib/findings";
import { formatDate, formatDateTime } from "@/lib/format";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";

const PAGE = 25;
const DAYS = 30;

function Bars({ rows, label, onPick, active }: { rows: { key: string; count: number }[]; label: (k: string) => string; onPick?: (k: string) => void; active?: string }) {
  const max = Math.max(0, ...rows.map((r) => r.count));
  return (
    <ul style={{ listStyle: "none", padding: 0, margin: 0 }}>
      {rows.map((r) => {
        const inner = (
          <>
            <span dir="auto">{label(r.key)}</span>
            <span style={{ background: "var(--accent-bg)", borderRadius: 4, height: 10 }} aria-hidden="true">
              <span style={{ display: "block", height: "100%", width: `${barPercent(r.count, max)}%`, background: "var(--brand)", borderRadius: 4 }} />
            </span>
            <span dir="ltr" style={{ textAlign: "end" }}>{r.count}</span>
          </>
        );
        const grid = { display: "grid", gridTemplateColumns: "minmax(110px, 1fr) 3fr 3rem", gap: ".6rem", alignItems: "center", marginBlockEnd: ".3rem" } as const;
        return (
          <li key={r.key}>
            {onPick ? (
              <button type="button" className="bar-btn" style={grid} aria-pressed={active === r.key} onClick={() => onPick(r.key)}>{inner}</button>
            ) : (
              <div style={grid}>{inner}</div>
            )}
          </li>
        );
      })}
    </ul>
  );
}

// The days as one row of thin bars (a sparkline): 30 mostly-empty rows would say less in more space.
function Spark({ rows, lang }: { rows: { key: string; count: number }[]; lang: "ar" | "en" }) {
  const { bars, peak } = sparkBars(rows);
  const W = 300;
  const H = 44;
  const step = W / Math.max(1, bars.length);
  return (
    <figure className="spark" dir="ltr">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={peak ? `${peak.count} · ${formatDate(`${peak.key}T12:00:00Z`, lang)}` : "0"} preserveAspectRatio="none">
        {bars.map((b, i) => (
          <rect key={b.key} x={i * step + 1} y={H - b.h * H} width={Math.max(1, step - 2)} height={Math.max(b.count ? 2 : 1, b.h * H)} className={b.count ? "bar" : "bar zero"}>
            <title>{`${formatDate(`${b.key}T12:00:00Z`, lang)}: ${b.count}`}</title>
          </rect>
        ))}
      </svg>
    </figure>
  );
}

export function AuditView() {
  const { t, lang } = useI18n();
  const { me } = useAuth();
  const a = t.audit;
  const full = !!me?.capabilities.includes("read_audit_log");
  const [summary, setSummary] = useState<AuditSummary | null>(null);
  const [summaryFailed, setSummaryFailed] = useState(false);
  const [log, setLog] = useState<AuditLog | null>(null);
  const [failed, setFailed] = useState(false);
  const [page, setPage] = useState(0);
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
    const qs = new URLSearchParams({ limit: String(PAGE), offset: String(page * PAGE) });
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
  }, [full, applied, page]);

  // A click on a kind of event filters the table above to it and brings the table into view.
  const tableRef = useRef<HTMLElement>(null);
  function pickEvent(ev: string) {
    const next = { ...draft, event: applied.event === ev ? "" : ev };
    setDraft(next);
    setApplied(next);
    setPage(0);
    tableRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  return (
    <>
      {full && (
        <section className="card" aria-labelledby="log-title" ref={tableRef}>
          <h2 id="log-title">{a.logTitle}</h2>
          {!me?.capabilities.includes("read_audit_emails") && <p className="muted small" role="note">{a.emailsMasked}</p>}
          <form
            className="row"
            onSubmit={(e) => {
              e.preventDefault();
              setPage(0);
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
                setPage(0);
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
                        <td dir="ltr">{formatDateTime(r.at, lang)}</td>
                        <td>{label(r.event)}</td>
                        <td dir="ltr">{r.email ?? a.system}</td>
                        <td dir="ltr">{r.ip ?? ""}</td>
                        <td dir="ltr" style={{ overflowWrap: "anywhere" }}>{detailText(r.detail)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <nav className="pager" aria-label={a.pager}>
                <button type="button" className="btn-quiet" disabled={page === 0} onClick={() => setPage((n) => n - 1)}>{a.prev}</button>
                <span className="muted" dir="ltr">{fill(a.pageOf, { page: page + 1, pages: pageCount(log.total, PAGE) })} · {fill(a.showing, { shown: log.items.length, total: log.total })}</span>
                <button type="button" className="btn-quiet" disabled={(page + 1) * PAGE >= log.total} onClick={() => setPage((n) => n + 1)}>{a.next}</button>
              </nav>
            </>
          )}
        </section>
      )}
      <section className="card" aria-labelledby="sum-title">
        <h2 id="sum-title">{fill(a.summaryTitle, { days: DAYS })}</h2>
        {!full && <p className="muted">{a.summaryOnly}</p>}
        {summaryFailed && <p role="alert">{a.failed}</p>}
        {summary && (
          <>
            <p className="muted">{fill(a.total, { n: summary.total })}</p>
            <h3>{a.byEvent}</h3>
            <Bars rows={summary.by_event} label={label} onPick={full ? pickEvent : undefined} active={applied.event} />
            <h3>{a.byDay}</h3>
            <Spark rows={summary.by_day} lang={lang} />
          </>
        )}
      </section>

    </>
  );
}
