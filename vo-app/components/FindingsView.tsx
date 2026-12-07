"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { FindingDetail } from "@/components/FindingDetail";
import { apiFetch } from "@/lib/api";
import {
  SEVERITIES, SORTS, filtersActive, filtersFromQuery, filtersToQuery, fill, pick,
  type Filters, type Finding, type FindingDetail as Detail, type FindingList,
} from "@/lib/findings";
import { formatDateTime, formatRelative } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { usePageContext } from "@/lib/pageContext";
import { shortcutKey, stepIndex } from "@/lib/shortcuts";

type Props = {
  // "alerts": All findings, for oversight, with every filter.
  // "review": My queue: open, undecided, Medium and above. Search and sort only.
  mode: "alerts" | "review";
};

const PAGE = 50;

export function FindingsView({ mode }: Props) {
  const { t, lang } = useI18n();
  const f = t.findings;
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();

  // The filters and the open finding live in the address bar: a reload, the back button and a shared link all keep them.
  const filters = useMemo(() => filtersFromQuery((k) => params.get(k)), [params]);
  const selected = params.get("f");
  const [search, setSearch] = useState(filters.q);
  const [list, setList] = useState<FindingList | null>(null);
  const [limit, setLimit] = useState(PAGE);
  const [failed, setFailed] = useState(false);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [help, setHelp] = useState(false);
  const rowsRef = useRef<HTMLUListElement>(null);

  const go = useCallback(
    (next: Filters, sel: string | null) => {
      const qs = filtersToQuery(next, sel);
      router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
    },
    [router, pathname],
  );
  const setFilters = (patch: Partial<Filters>) => { setLimit(PAGE); go({ ...filters, ...patch }, selected); };

  // typing in the search box updates the address a moment after the last key
  useEffect(() => {
    if (search === filters.q) return;
    const id = setTimeout(() => setFilters({ q: search }), 300);
    return () => clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [search]);
  useEffect(() => setSearch(filters.q), [filters.q]);

  const load = useCallback(async () => {
    const qs = new URLSearchParams({ limit: String(limit), sort: filters.sort });
    if (filters.q.trim()) qs.set("q", filters.q.trim());
    if (mode === "alerts") {
      if (filters.severity !== "all") qs.set("severity", filters.severity);
      if (filters.rule) qs.set("rule", filters.rule);
      qs.set("state", filters.state);
    }
    try {
      const res = await apiFetch(mode === "review" ? `/review/findings?${qs}` : `/findings?${qs}`);
      if (!res.ok) throw new Error(String(res.status));
      setList((await res.json()) as FindingList);
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, [mode, filters, limit]);

  useEffect(() => { void load(); }, [load]);

  useEffect(() => {
    if (!selected) return setDetail(null);
    let live = true;
    apiFetch(`/findings/${selected}`)
      .then(async (r) => (r.ok ? ((await r.json()) as Detail) : null))
      .then((d) => live && setDetail(d))
      .catch(() => live && setDetail(null));
    return () => { live = false; };
  }, [selected]);

  const select = useCallback((id: string | null) => go(filters, id), [go, filters]);

  // On a wide screen the detail pane sits beside the list, so open the top finding instead of showing an empty pane.
  // Once per visit: choosing "back" or clearing the choice must not re-open it. On a phone the detail is full screen, so never.
  const autoOpened = useRef(false);
  useEffect(() => {
    if (autoOpened.current || !list) return;
    if (selected) { autoOpened.current = true; return; }
    if (list.items.length === 0) return;
    autoOpened.current = true;
    if (window.matchMedia("(min-width: 801px)").matches) select(list.items[0].id);
  }, [list, selected, select]);

  const changed = useCallback((d: Detail) => {
    setDetail(d);
    setList((l) => (l ? { ...l, items: l.items.map((x) => (x.id === d.id ? { ...x, ack_count: d.ack_count, acked_by_me: d.acked_by_me } : x)) } : l));
  }, []);

  // Keyboard: j / k move through the list, ? opens the help; Escape closes the full-screen detail on a phone.
  const items = list?.items ?? [];
  // The open finding is the chat's page context (the chip in the floating chat); the server looks the finding up itself.
  const openItem = selected ? items.find((x) => x.id === selected) : undefined;
  usePageContext(openItem ? { kind: "finding", id: openItem.id, label: openItem.reference } : null);
  // The keyboard position is kept here and updated at once: the address (and so `selected`) catches up a moment later,
  // and two quick key presses must not both start from the old place.
  const cursor = useRef(-1);
  useEffect(() => { cursor.current = items.findIndex((x) => x.id === selected); }, [items, selected]);
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") { setHelp(false); return; }
      const k = shortcutKey(e);
      if (!k) return;
      if (k === "j" || k === "k") {
        const i = stepIndex(cursor.current, items.length, k);
        if (i >= 0) {
          cursor.current = i;
          e.preventDefault();
          select(items[i].id);
          rowsRef.current?.querySelector<HTMLElement>(`[data-id="${items[i].id}"]`)?.scrollIntoView({ block: "nearest" });
        }
      } else if (k === "?") {
        e.preventDefault();
        setHelp((h) => !h);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [items, selected, select]);

  const counts = list?.open_counts;
  const ruleName = filters.rule
    ? (() => { const x = items.find((i) => i.rule_code === filters.rule); return x ? pick(lang, x.rule_name_en ?? x.rule_code, x.rule_name_ar ?? x.rule_code) : filters.rule; })()
    : "";
  const active = filtersActive(filters);

  const row = (x: Finding) => {
    const title = pick(lang, x.title_en, x.title_ar);
    return (
      <li key={x.id}>
        <button type="button" className="finding-row" data-id={x.id} data-selected={x.id === selected} aria-current={x.id === selected ? "true" : undefined} onClick={() => select(x.id)}>
          <span className={`pill sev-${x.severity}`}>{f.severity[x.severity]}</span>
          <span className="finding-main">
            <strong title={title}>{title}</strong>
            <small>
              <span dir="ltr">{x.reference}</span> · <span title={formatDateTime(x.created_at, lang)}>{formatRelative(x.created_at, lang)}</span>
            </small>
          </span>
          {x.acked_by_me && <span className="seen-mark" aria-label={f.seenBy} title={f.seenBy}>✓</span>}
          <span className="score" dir="ltr">{x.score}</span>
        </button>
      </li>
    );
  };

  return (
    <>
      {list?.has_demo && <div className="banner-info" role="note">{f.demoBanner}</div>}

      <div className="findings" data-open={selected ? "true" : "false"}>
        <div className="findings-list">
          <div className="filters">
            <label className="field grow">
              <span className="sr-only">{f.searchLabel}</span>
              <input type="search" placeholder={f.search} value={search} onChange={(e) => setSearch(e.target.value)} maxLength={200} aria-label={f.searchLabel} />
            </label>
            <label className="inline-field">
              <span>{f.sortLabel}</span>
              <select value={filters.sort} onChange={(e) => setFilters({ sort: e.target.value as Filters["sort"] })}>
                {SORTS.map((s) => <option key={s} value={s}>{f.sorts[s]}</option>)}
              </select>
            </label>
            <button type="button" className="icon-btn" aria-expanded={help} aria-label={f.kbd.help} title={f.kbd.help} onClick={() => setHelp((h) => !h)}>?</button>
          </div>

          {help && (
            <div className="popover" role="dialog" aria-label={f.kbd.help}>
              <strong>{f.kbd.help}</strong>
              <dl className="kbd-list">
                <div><dt><kbd>j</kbd></dt><dd>{f.kbd.next}</dd></div>
                <div><dt><kbd>k</kbd></dt><dd>{f.kbd.previous}</dd></div>
                {mode === "review" && (
                  <>
                    <div><dt><kbd>v</kbd></dt><dd>{f.kbd.valid}</dd></div>
                    <div><dt><kbd>e</kbd></dt><dd>{f.kbd.error}</dd></div>
                    <div><dt><kbd>f</kbd></dt><dd>{f.kbd.fraud}</dd></div>
                    <div><dt><kbd>Enter</kbd></dt><dd>{f.kbd.save}</dd></div>
                  </>
                )}
                <div><dt><kbd>?</kbd></dt><dd>{f.kbd.help}</dd></div>
              </dl>
              <button type="button" className="btn-quiet" onClick={() => setHelp(false)}>{f.kbd.close}</button>
            </div>
          )}

          {mode === "alerts" && (
            <div className="filters">
              <div className="chips" role="group" aria-label={f.severityLabel}>
                <button type="button" className="chip" aria-pressed={filters.severity === "all"} onClick={() => setFilters({ severity: "all" })}>{f.all}</button>
                {SEVERITIES.map((s) => (
                  <button key={s} type="button" className="chip" aria-pressed={filters.severity === s} onClick={() => setFilters({ severity: s })}>
                    {f.severity[s]}
                    {counts && <span className="chip-n" dir="ltr">{counts[s]}</span>}
                  </button>
                ))}
              </div>
              <label className="inline-field">
                <span>{f.stateLabel}</span>
                <select value={filters.state} onChange={(e) => setFilters({ state: e.target.value as Filters["state"] })}>
                  <option value="open">{f.state.open}</option>
                  <option value="resolved">{f.state.resolved}</option>
                  <option value="all">{f.state.all}</option>
                </select>
              </label>
              {filters.rule && (
                <button type="button" className="chip" aria-pressed="true" onClick={() => setFilters({ rule: "" })} title={f.clearFilters}>
                  {f.check}: {ruleName} ✕
                </button>
              )}
            </div>
          )}

          {failed && <p className="error" role="alert">{f.failed}</p>}
          {list && items.length === 0 && (
            active ? (
              <div className="empty">
                <p>{f.noMatch}</p>
                <button type="button" className="btn-quiet" onClick={() => go({ ...filters, q: "", severity: "all", state: "open", rule: "" }, null)}>{f.clearFilters}</button>
              </div>
            ) : (
              <p className="muted">{mode === "review" ? f.queueEmpty : f.empty}</p>
            )
          )}
          {items.length > 0 && (
            <>
              <ul className="finding-rows" ref={rowsRef}>{items.map(row)}</ul>
              <p className="muted small">{fill(f.showing, { shown: items.length, total: list!.total })}</p>
              {items.length < list!.total && (
                <button type="button" className="btn-quiet" onClick={() => setLimit((n) => n + PAGE)}>{f.loadMore}</button>
              )}
            </>
          )}
        </div>

        <div className="findings-detail">
          {detail ? (
            <FindingDetail finding={detail} onChanged={changed} onDecided={load} onConflict={load} onBack={() => select(null)} />
          ) : (
            <div className="card muted">{f.select}</div>
          )}
        </div>
      </div>
    </>
  );
}
