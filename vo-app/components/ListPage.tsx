"use client";

import { useMemo, useState } from "react";
import { Drawer } from "@/components/Drawer";
import { fill } from "@/lib/findings";
import { useI18n } from "@/lib/i18n/provider";
import { filterRows } from "@/lib/listFilter";

export type Column<R> = { key: string; header: string; cell: (r: R) => React.ReactNode };
export type StatusOption = { value: string; label: string };

// One list screen: header, search, status filter, a table, a details drawer and an empty state. `rows` null = still loading, `failed` = the load failed.
// The Automation pages are all built on it, so they look and behave alike.
export function ListPage<R>({
  title,
  intro,
  rows,
  failed,
  columns,
  rowId,
  searchText,
  statuses,
  statusOf,
  detailTitle,
  detail,
  empty,
}: {
  title: string;
  intro: string;
  rows: R[] | null;
  failed?: boolean;
  columns: Column<R>[];
  rowId: (r: R) => string;
  searchText: (r: R) => string;
  statuses?: StatusOption[];
  statusOf?: (r: R) => string;
  detailTitle: (r: R) => string;
  detail: (r: R) => React.ReactNode;
  empty: { title: string; body: string };
}) {
  const { t } = useI18n();
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("");
  const [openId, setOpenId] = useState<string | null>(null);

  const shown = useMemo(() => (rows ? filterRows(rows, query, status, searchText, statusOf) : []), [rows, query, status, searchText, statusOf]);
  const open = rows?.find((r) => rowId(r) === openId) ?? null;

  return (
    <>
      <header className="page-head">
        <div>
          <h1>{title}</h1>
          <p className="muted" style={{ marginBlockEnd: 0 }}>{intro}</p>
        </div>
      </header>

      {failed && <p className="error" role="alert">{t.lists.loadFailed}</p>}
      {!failed && rows === null && <p className="muted" role="status">{t.lists.loading}</p>}

      {rows && rows.length === 0 && (
        <section className="empty-state">
          <h2>{empty.title}</h2>
          <p className="muted">{empty.body}</p>
        </section>
      )}

      {rows && rows.length > 0 && (
        <>
          <div className="filters">
            <label className="inline-field">
              <span className="sr-only">{t.lists.searchLabel}</span>
              <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder={t.lists.searchPlaceholder} dir="auto" style={{ minWidth: 240 }} />
            </label>
            {statuses && (
              <label className="inline-field">
                <span>{t.lists.statusLabel}</span>
                <select value={status} onChange={(e) => setStatus(e.target.value)}>
                  <option value="">{t.lists.statusAll}</option>
                  {statuses.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
                </select>
              </label>
            )}
            <span className="muted" role="status">{fill(t.lists.showing, { shown: shown.length, total: rows.length })}</span>
          </div>

          {shown.length === 0 ? (
            <p className="muted">{t.lists.noMatch}</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>{columns.map((c) => <th key={c.key} scope="col">{c.header}</th>)}</tr>
                </thead>
                <tbody>
                  {shown.map((r) => (
                    <tr key={rowId(r)} className="row-click" data-selected={rowId(r) === openId}>
                      {columns.map((c, i) => (
                        <td key={c.key}>
                          {i === 0 ? (
                            <button type="button" className="row-link" onClick={() => setOpenId(rowId(r))} aria-haspopup="dialog">{c.cell(r)}</button>
                          ) : c.cell(r)}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}

      {open && <Drawer title={detailTitle(open)} onClose={() => setOpenId(null)}>{detail(open)}</Drawer>}
    </>
  );
}
