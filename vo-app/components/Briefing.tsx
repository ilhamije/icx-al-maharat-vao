"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { EvidenceTable } from "@/components/EvidenceTable";
import { Icon } from "@/components/Icon";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { changeShort, changeTone } from "@/lib/boards";
import { CHANNELS, footState, headlinesOf, type Briefing as Data, type Headline } from "@/lib/briefing";
import { clientName } from "@/lib/client";
import { fill } from "@/lib/findings";
import { DEFAULT_CURRENCY, formatCompact, formatDate, formatDateTime, formatMoney, formatRelative } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { countText } from "@/lib/plural";

type Failure = "failed" | "noData" | "notOn";

type Props = {
  // A stored copy: a routine's delivered report (plans/routines-design.md, 2026-12-18). It is drawn and printed exactly as the live page, but
  // nothing is read and there is no refresh, so the figures stay as they were when the routine ran. Left out: GET /briefing is read on opening.
  data?: Data;
  title?: string; // the heading over the sheet; the live page's own when left out
  note?: React.ReactNode; // a line under the heading (who delivered the copy, and when); not printed
};

// The daily executive briefing (SOW S17): one page in the SOW's document layout, built from GET /briefing when it is opened. Figures only; the
// headlines are filled in from the figures by code. It prints (or saves as PDF) on its own, in the language the page is in.
export function Briefing({ data: given, title, note }: Props = {}) {
  const { t, lang } = useI18n();
  const b = t.briefing;
  const { me } = useAuth();
  const [data, setData] = useState<Data | null>(given ?? null);
  const [loading, setLoading] = useState(!given);
  const [failure, setFailure] = useState<Failure | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const r = await apiFetch("/briefing");
      if (!r.ok) {
        setFailure(r.status === 503 ? "notOn" : r.status === 409 ? "noData" : "failed");
        return;
      }
      setData((await r.json()) as Data);
      setFailure(null);
    } catch {
      setFailure("failed");
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => {
    if (given) {
      setData(given);
      setLoading(false);
      return;
    }
    void load();
  }, [load, given]);

  // a figure inside a translated sentence is isolated, so "SAR 7,500.00" keeps its order in an Arabic sentence
  const iso = (s: string) => `⁨${s}⁩`;
  const money = (v: number) => iso(formatMoney(v, null, lang));
  const pct = (v: number) => `${v.toFixed(1)}%`;
  const openPath = me?.capabilities.includes("decide_findings") ? "/review" : "/alerts";

  if (!data) {
    return (
      <div className="br">
        <h1 className="br-h1">{title ?? b.title}</h1>
        {failure ? <p className={failure === "failed" ? "error" : "muted"} role={failure === "failed" ? "alert" : "status"}>{b[failure]}</p>
          : <p className="muted" role="status">{b.loading}</p>}
      </div>
    );
  }

  const H = b.headlines;
  const text = (h: Headline): string => {
    switch (h.key) {
      case "salesUp":
      case "salesDown":
        return fill(H[h.key], { value: money(h.value), pct: changeShort(h.pct) });
      case "salesFlat":
      case "salesNoCompare":
      case "collectedOnly":
      case "overdueOnly":
        return fill(H[h.key], { value: money(h.value) });
      case "collected":
        return fill(H.collected, { value: money(h.value), pct: pct(h.pct) });
      case "overdue":
        return fill(H.overdue, { value: money(h.value), n: h.n, pct: pct(h.pct) });
      case "highOpen":
        return countText(H.highOpen, h.n, lang);
      case "proposals":
        return countText(H.proposals, h.n, lang);
      default:
        return H[h.key];
    }
  };
  const subject = (h: Headline) => (h.key.startsWith("sales") ? H.subjects.sales : h.key.startsWith("collected") ? H.subjects.collected
    : h.key.includes("verdue") ? H.subjects.overdue : H.subjects.control);

  const tone = changeTone(data.sales.change_pct);
  const foot = footState(data);
  const day = (d: string) => formatDate(`${d}T12:00:00Z`, lang);
  const decisions = data.findings.decisions;

  return (
    <div className="br">
      <div className="br-bar">
        <h1 className="br-h1">{title ?? b.title}</h1>
        <div className="br-actions">
          {!given && <button type="button" className="btn btn-quiet" disabled={loading} onClick={() => void load()}>{t.overview.money.refresh}</button>}
          <button type="button" className="btn" onClick={() => window.print()}>{b.print}</button>
        </div>
      </div>
      {note && <div className="br-frozen">{note}</div>}
      {failure === "failed" && <p className="error" role="alert">{b.failed}</p>}

      <div className="br-wrap">
        <article className="card br-paper" aria-labelledby="br-title">
          <p className="br-no">{fill(b.number, { number: iso(data.number) })}</p>
          <header className="br-head">
            <div className="br-logo"><span lang="ar" dir="rtl">{clientName("ar") || t.shell.brandSub}</span>{clientName("en") && <small>{clientName("en")}</small>}</div>
            <div className="br-titles">
              <h2 id="br-title" lang="en" dir="ltr">Daily Executive Briefing</h2>
              <p lang="ar" dir="rtl">الإحاطة التنفيذية اليومية</p>
            </div>
            <b className="br-date">{formatDate(`${data.date}T12:00:00Z`, lang)}</b>
          </header>
          <p className="br-prep">{fill(b.prepared, { time: formatDateTime(data.generated_at, lang) })}</p>

          <div className="br-kpis">
            <div>
              <small>{b.kpi.sales}</small>
              <b className="num" dir="ltr" title={formatMoney(data.sales.value, null, lang)}>{formatCompact(data.sales.value)}</b>
              <span className={tone === "up" ? "br-up" : tone === "down" ? "br-down" : "muted"}>
                {data.sales.change_pct === null ? b.kpi.noCompare
                  : <><span dir="ltr">{tone === "up" ? "▲" : tone === "down" ? "▼" : ""} {changeShort(data.sales.change_pct)}</span> {b.kpi.vsLastMonth}</>}
              </span>
            </div>
            <div>
              <small>{b.kpi.collected}</small>
              <b className="num" dir="ltr" title={formatMoney(data.collected.value, null, lang)}>{formatCompact(data.collected.value)}</b>
              <span className="muted">{data.collected.of_invoiced_pct === null ? b.kpi.noInvoiced : fill(b.kpi.ofInvoiced, { pct: pct(data.collected.of_invoiced_pct) })}</span>
            </div>
            <div>
              <small>{b.kpi.receivables}</small>
              <b className="num" dir="ltr" title={formatMoney(data.receivables.open, null, lang)}>{formatCompact(data.receivables.open)}</b>
              <span className={data.receivables.overdue > 0 ? "br-down" : "muted"}>{fill(b.kpi.overdue, { value: iso(formatCompact(data.receivables.overdue)) })}</span>
            </div>
            <div>
              <small>{b.kpi.findings}</small>
              <b className="num">{data.findings.high}</b>
              <span className="muted">{countText(b.kpi.waiting, data.findings.proposals_waiting, lang)}</span>
            </div>
          </div>
          <p className="br-unit">{fill(b.unit, { currency: iso(DEFAULT_CURRENCY), from: day(data.date_from), to: day(data.date_to), pfrom: day(data.previous_from), pto: day(data.previous_to) })}</p>

          <h3>{b.headlinesTitle}</h3>
          <ol className="br-hl">
            {headlinesOf(data).map((h, i) => <li key={i}><b>{subject(h)}.</b> {text(h)}</li>)}
          </ol>

          {decisions && (
            <>
              <h3>{b.decisions.title}</h3>
              {decisions.length === 0 ? <p className="muted">{b.decisions.none}</p> : (
                <table className="br-table">
                  <thead><tr><th scope="col">#</th><th scope="col">{b.decisions.what}</th><th scope="col">{b.decisions.since}</th></tr></thead>
                  <tbody>
                    {decisions.map((d, i) => (
                      <tr key={d.finding_id}>
                        <td className="num">{i + 1}</td>
                        <td>
                          <Link href={`${openPath}?f=${encodeURIComponent(d.finding_id)}`}>{lang === "ar" ? d.title_ar : d.title_en}</Link>
                          {" · "}<bdi dir="ltr" className="num">{d.reference}</bdi>{d.demo && <span className="muted"> · {b.decisions.demo}</span>}
                        </td>
                        <td>{formatRelative(d.created_at, lang)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              <p className="br-note">{b.decisions.note}</p>
            </>
          )}

          <footer className="br-foot">
            {foot === "reconciled" ? fill(b.foot.reconciled, { time: formatDateTime(data.proof.checked_at, lang) })
              : foot === "stale" ? fill(b.foot.stale, { time: formatDateTime(data.data.data_time, lang) }) : b.foot.unproven}
            {" · "}{b.foot.how}
          </footer>
        </article>

        <aside className="br-side" aria-labelledby="br-deliv">
          <h2 id="br-deliv">{b.deliv.title}</h2>
          <ul>
            {CHANNELS.map((c) => (
              <li key={c.key} className={c.built ? undefined : "br-off"}>
                <Icon name={c.built ? "check" : "clock"} size={16} />
                <div><b>{b.deliv[c.key].title}</b><small>{b.deliv[c.key].text}</small></div>
              </li>
            ))}
          </ul>
          <details className="br-evidence">
            <summary>{b.evidence}</summary>
            {data.evidence.map((e, i) => <EvidenceTable key={i} e={e} />)}
          </details>
        </aside>
      </div>
    </div>
  );
}
