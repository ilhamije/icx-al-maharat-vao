"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { FindingDetail } from "@/components/FindingDetail";
import { apiFetch } from "@/lib/api";
import {
  SEVERITIES,
  fill,
  pick,
  type Finding,
  type FindingDetail as Detail,
  type FindingList,
  type Severity,
} from "@/lib/findings";
import { useI18n } from "@/lib/i18n/provider";

type Props = {
  // "alerts": the Alerts Centre feed with severity and status filters.
  // "review": the reviewer's queue (medium and high, undecided), no filters.
  mode: "alerts" | "review";
};

const PAGE = 50;

export function FindingsView({ mode }: Props) {
  const { t, lang } = useI18n();
  const f = t.findings;
  const [severity, setSeverity] = useState<Severity | "all">("all");
  const [state, setState] = useState<"open" | "resolved" | "all">("open");
  const [list, setList] = useState<FindingList | null>(null);
  const [limit, setLimit] = useState(PAGE);
  const [failed, setFailed] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);
  const detailRef = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    const qs = new URLSearchParams({ limit: String(limit) });
    if (mode === "alerts") {
      if (severity !== "all") qs.set("severity", severity);
      qs.set("state", state);
    }
    const path = mode === "review" ? `/review/findings?${qs}` : `/findings?${qs}`;
    try {
      const res = await apiFetch(path);
      if (!res.ok) throw new Error(String(res.status));
      setList((await res.json()) as FindingList);
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, [mode, severity, state, limit]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    if (!selected) return setDetail(null);
    let live = true;
    apiFetch(`/findings/${selected}`)
      .then(async (r) => (r.ok ? ((await r.json()) as Detail) : null))
      .then((d) => live && setDetail(d))
      .catch(() => live && setDetail(null));
    return () => {
      live = false;
    };
  }, [selected]);

  function open(id: string) {
    setSelected(id);
    // On a phone the detail sits under the list; bring it into view.
    requestAnimationFrame(() => detailRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }));
  }

  function changed(d: Detail) {
    setDetail(d);
    setList((l) =>
      l ? { ...l, items: l.items.map((x) => (x.id === d.id ? { ...x, ack_count: d.ack_count, acked_by_me: d.acked_by_me } : x)) } : l,
    );
  }

  const counts = list?.open_counts;
  const row = (x: Finding) => (
    <li key={x.id}>
      <button type="button" className="finding-row" data-selected={x.id === selected} onClick={() => open(x.id)}>
        <span className={`pill sev-${x.severity}`}>{f.severity[x.severity]}</span>
        <span className="finding-main">
          <strong>{pick(lang, x.title_en, x.title_ar)}</strong>
          <small dir="ltr">{x.reference}</small>
        </span>
        <span className="score" dir="ltr">{x.score}</span>
        {x.source === "demo" && <span className="pill demo">{f.demo}</span>}
        {x.acked_by_me && <span className="ok" aria-label={f.acked}>✓</span>}
      </button>
    </li>
  );

  return (
    <div className="findings">
      <div className="findings-list">
        {mode === "alerts" && (
          <div className="filters">
            <div className="chips" role="group" aria-label={t.nav.alerts}>
              <button type="button" className="chip" aria-pressed={severity === "all"} onClick={() => setSeverity("all")}>
                {f.all}
              </button>
              {SEVERITIES.map((s) => (
                <button key={s} type="button" className="chip" aria-pressed={severity === s} onClick={() => setSeverity(s)}>
                  {f.severity[s]}
                  {counts && <span className="chip-n" dir="ltr">{counts[s]}</span>}
                </button>
              ))}
            </div>
            <label className="inline-field">
              <span>{f.stateLabel}</span>
              <select value={state} onChange={(e) => setState(e.target.value as typeof state)}>
                <option value="open">{f.state.open}</option>
                <option value="resolved">{f.state.resolved}</option>
                <option value="all">{f.state.all}</option>
              </select>
            </label>
          </div>
        )}

        {failed && <p className="error">{f.failed}</p>}
        {list && list.items.length === 0 && (
          <p className="muted">{mode === "review" ? f.queueEmpty : f.empty}</p>
        )}
        {list && list.items.length > 0 && (
          <>
            <ul className="finding-rows">{list.items.map(row)}</ul>
            <p className="muted small">{fill(f.showing, { shown: list.items.length, total: list.total })}</p>
            {list.items.length < list.total && (
              <button type="button" className="btn-quiet" onClick={() => setLimit((n) => n + PAGE)}>{f.loadMore}</button>
            )}
          </>
        )}
      </div>

      <div className="findings-detail" ref={detailRef}>
        {detail ? (
          <FindingDetail finding={detail} onChanged={changed} onDecided={load} onConflict={load} />
        ) : (
          <div className="card muted">{f.select}</div>
        )}
      </div>
    </div>
  );
}
