"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { FailureNote, InvoiceTabs, StatusPill, useAmount, useDay, useDocWords } from "@/components/InvoiceBits";
import { fill } from "@/lib/findings";
import { DEFAULT_CURRENCY } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import {
  amountText, fetchInvoices, filtersFromQuery, filtersToQuery, KINDS, ORDERS, PAGE_SIZE, pageCount, rowStatus, STATUSES,
  type Failure, type InvoiceFilters, type InvoiceList,
} from "@/lib/invoices";
import { countText } from "@/lib/plural";

// The invoice list (plans/invoices-design.md, 2026-12-18): customer invoices and credit notes, or vendor bills and refunds, posted only, read
// by code from the copy of Odoo. The filters live in the address bar, so the back button from an invoice returns to the same list and page.
export function InvoicesView() {
  const { t, lang } = useI18n();
  const w = t.invoices;
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const filters = useMemo(() => filtersFromQuery((k) => params.get(k)), [params]);
  const [search, setSearch] = useState(filters.q);
  const [dates, setDates] = useState({ from: filters.from, to: filters.to });
  // the rows with the side they were read for: while the other side loads, the old rows keep their own column heading
  const [data, setData] = useState<(InvoiceList & { kind: InvoiceFilters["kind"] }) | null>(null);
  const [failure, setFailure] = useState<{ failure: Failure; detail: string | null } | null>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0); // the refresh button reads again with the same filters
  const day = useDay();
  const amount = useAmount();
  const words = useDocWords();

  const go = useCallback((next: InvoiceFilters) => {
    const qs = filtersToQuery(next);
    router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
  }, [router, pathname]);
  // any change of filter starts again on the first page
  const set = (patch: Partial<InvoiceFilters>) => go({ ...filters, page: 0, ...patch });

  // typing in the search box updates the address a moment after the last key (as the findings list does)
  useEffect(() => {
    if (search === filters.q) return;
    const id = setTimeout(() => set({ q: search }), 350);
    return () => clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [search]);
  useEffect(() => setSearch(filters.q), [filters.q]);
  useEffect(() => setDates({ from: filters.from, to: filters.to }), [filters.from, filters.to]);

  useEffect(() => {
    let live = true;
    setLoading(true);
    fetchInvoices(filters).then((r) => {
      if (!live) return;
      if (r.ok) {
        setData({ ...r.data, kind: filters.kind });
        setFailure(null);
      } else {
        setData(null); // rows of the filters before would read as the answer to these
        setFailure({ failure: r.failure, detail: r.detail });
      }
      setLoading(false);
    });
    return () => {
      live = false;
    };
  }, [filters, tick]);

  const supplier = (data?.kind ?? filters.kind) === "supplier";
  const rows = data?.rows ?? [];
  const pages = pageCount(data?.total ?? 0, PAGE_SIZE);
  const open = (id: number) => router.push(`/invoices/${id}`);

  return (
    <div className="ib iv">
      <header className="ib-head">
        <div className="ib-head-text">
          <h1 className="ib-title">{w.title}</h1>
          <p className="ib-sub">{w.sub}</p>
        </div>
        <button type="button" className="btn btn-quiet" disabled={loading} onClick={() => setTick((n) => n + 1)}>{w.refresh}</button>
      </header>
      <InvoiceTabs active="list" />

      <section className="card ib-card iv-controls" aria-label={w.title}>
        <div className="iv-bar">
          <div className="seg" role="group" aria-label={w.kind.label}>
            {KINDS.map((k) => (
              <button key={k} type="button" aria-pressed={filters.kind === k} onClick={() => set({ kind: k })}>{w.kind[k]}</button>
            ))}
          </div>
          <label className="iv-search">
            <span className="sr-only">{w.search}</span>
            <input type="search" value={search} placeholder={w.searchHint} dir="auto" maxLength={100} onChange={(e) => setSearch(e.target.value)} />
          </label>
          <label className="inline-field">
            <span>{w.order.label}</span>
            <select value={filters.order} onChange={(e) => set({ order: e.target.value as InvoiceFilters["order"] })}>
              {ORDERS.map((o) => <option key={o} value={o}>{w.order[o]}</option>)}
            </select>
          </label>
        </div>
        <div className="iv-bar">
          <div className="chips" role="group" aria-label={w.status.label}>
            {STATUSES.map((s) => (
              <button key={s} type="button" className="chip" aria-pressed={filters.status === s} onClick={() => set({ status: s })}>{w.status[s]}</button>
            ))}
          </div>
          <form
            className="iv-dates"
            onSubmit={(e) => {
              e.preventDefault();
              set({ from: dates.from, to: dates.to });
            }}
          >
            <label className="inline-field">
              <span>{w.from}</span>
              <input type="date" value={dates.from} onChange={(e) => setDates({ ...dates, from: e.target.value })} />
            </label>
            <label className="inline-field">
              <span>{w.to}</span>
              <input type="date" value={dates.to} onChange={(e) => setDates({ ...dates, to: e.target.value })} />
            </label>
            <button type="submit" className="btn btn-quiet">{w.apply}</button>
            {(filters.from || filters.to) && (
              <button type="button" className="btn btn-quiet" onClick={() => set({ from: "", to: "" })}>{w.clear}</button>
            )}
          </form>
        </div>
      </section>

      <section className="card ib-card" aria-busy={loading} aria-labelledby="iv-list">
        <h2 id="iv-list" className="sr-only">{w.tabs.list}</h2>
        {failure && <FailureNote failure={failure.failure} detail={failure.detail} />}
        {!data && !failure && <p className="muted" role="status">{w.loading}</p>}
        {data && rows.length === 0 && !failure && <p className="muted">{w.empty}</p>}
        {rows.length > 0 && (
          <div className="rc-scroll">
            <table className="rc-table iv-table">
              <thead>
                <tr>
                  <th scope="col">{w.cols.number}</th>
                  <th scope="col">{supplier ? w.cols.supplier : w.cols.customer}</th>
                  <th scope="col">{w.cols.date}</th>
                  <th scope="col">{w.cols.due}</th>
                  <th scope="col" className="rc-n">{w.cols.total}</th>
                  <th scope="col" className="rc-n">{w.cols.open}</th>
                  <th scope="col">{w.cols.status}</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  // the number is the link (keyboard and screen readers); a click anywhere on the row opens the same invoice
                  <tr
                    key={r.id}
                    className="iv-row"
                    onClick={(e) => {
                      if ((e.target as HTMLElement).closest("a")) return;
                      open(r.id);
                    }}
                  >
                    <td>
                      <Link className="iv-num" href={`/invoices/${r.id}`} dir="ltr">{r.number}</Link>
                      {(r.type === "credit_note" || r.type === "refund") && <small className="muted iv-type">{words.type(r.type)}</small>}
                    </td>
                    <td><bdi>{r.partner ?? ""}</bdi></td>
                    <td data-label={w.cols.date}><span dir="ltr">{day(r.invoice_date)}</span></td>
                    <td data-label={w.cols.due}>
                      <span dir="ltr">{day(r.due_date)}</span>
                      {rowStatus(r) === "overdue" && <small className="iv-late">{countText(w.daysOverdue, r.days_overdue ?? 0, lang)}</small>}
                    </td>
                    {/* the cell keeps the page's direction, so its figure lines up with the column's heading; the figure itself reads left to right */}
                    <td className="rc-n" data-label={w.cols.total}><span className="num">{amountText(r.total, amount)}</span></td>
                    <td className="rc-n" data-label={w.cols.open}><span className="num">{amountText(r.open_amount, amount, "dash")}</span></td>
                    <td><StatusPill row={r} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {data && data.total > 0 && (
          <nav className="pager" aria-label={w.pager}>
            <button type="button" className="btn btn-quiet" disabled={filters.page === 0 || loading} onClick={() => go({ ...filters, page: filters.page - 1 })}>{w.prev}</button>
            <span className="muted">
              {fill(w.pageOf, { page: filters.page + 1, pages })} · {fill(w.showing, { shown: rows.length, total: data.total })}
            </span>
            <button type="button" className="btn btn-quiet" disabled={filters.page + 1 >= pages || loading} onClick={() => go({ ...filters, page: filters.page + 1 })}>{w.next}</button>
          </nav>
        )}
        <p className="ib-note">{fill(w.currency, { currency: DEFAULT_CURRENCY })}</p>
      </section>
    </div>
  );
}
