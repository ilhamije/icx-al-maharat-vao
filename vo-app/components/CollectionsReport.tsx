"use client";

import Link from "next/link";
import { FillNodes, RecordNo } from "@/components/FillNodes";
import { useAmount, useDay } from "@/components/InvoiceBits";
import { useAuth } from "@/lib/auth";
import { clientName } from "@/lib/client";
import { fill } from "@/lib/findings";
import { formatDateTime, localeFor } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { amountText } from "@/lib/invoices";
import { missionNo } from "@/lib/missions";
import { collectionsCounts, countsText, decisionTone, isCollectionsReport, rowLinks, type InboxDetail } from "@/lib/schedules";

// One delivered collections follow-up (plans/routines-design.md, S5, 2026-12-18): the overdue customers over the routine's thresholds, what the
// run decided for each (a mission made, one it would make in shadow mode, already followed, a payment to check first, over the run's limit),
// with a link to the mission on the board and to the customer's statement. The copy is frozen at run time, like every delivered report. It
// prints as its own sheet (the page's heading above it does not print), like the statement. Nothing in it was sent to any customer.
export function CollectionsReportView({ item }: { item: InboxDetail }) {
  const { t, lang } = useI18n();
  const w = t.reports.collections;
  const { me } = useAuth();
  const caps = me?.capabilities ?? [];
  const day = useDay();
  const amount = useAmount();
  const p = item.payload;
  if (!isCollectionsReport(p)) return <p className="muted">{t.reports.item.unknownKind}</p>;

  const params = (p.params ?? {}) as Record<string, unknown>;
  const n = (k: string) => (typeof params[k] === "number" ? new Intl.NumberFormat(localeFor(lang)).format(params[k] as number) : null);
  const rules = { days: n("overdue_days"), min: n("min_amount_sar"), hold: n("unmatched_hold_sar"), max: n("max_missions") };
  const haveRules = Object.values(rules).every((v) => v !== null);
  const decisions = w.decisions as Record<string, string>;
  const summary = countsText(collectionsCounts(p), t.reports.runs.counts, lang);
  const belowMin = typeof p.summary.below_min === "number" && p.summary.below_min > 0;
  const brand = clientName(lang) || t.shell.brandSub;

  return (
    <article className="card iv-paper rp-coll" aria-labelledby="rp-coll-title">
      <header className="iv-paper-head">
        <div className="iv-paper-who">
          <span className="muted small">{brand}</span>
          <h2 id="rp-coll-title" dir="auto">{item.title}</h2>
          <p>{t.reports.kinds.collections_followup.name} · {t.reports.routines.modes[p.mode] ?? p.mode}</p>
        </div>
        {/* the date is a left-to-right isolate, so it keeps its order inside an Arabic sentence */}
        <p className="iv-paper-period">{fill(w.asOf, { date: `\u2066${day(p.as_of)}\u2069` })}</p>
      </header>

      <p className="rp-coll-sum"><strong>{summary}</strong></p>
      <p className="rp-coll-sent">{w.nothingSent}</p>
      <p className="ib-note">{p.mode === "act" ? w.act : w.shadow}</p>
      {haveRules && <p className="ib-note">{fill(w.rules, rules as Record<string, string>)}</p>}
      {p.data_time && <p className="ib-note">{fill(w.dataTime, { time: formatDateTime(p.data_time, lang) })}</p>}

      {p.rows.length === 0 ? (
        <p className="muted">{w.empty}</p>
      ) : (
        <div className="rc-scroll">
          <table className="rc-table rp-coll-table">
            <thead>
              <tr>
                <th scope="col">{w.cols.customer}</th>
                <th scope="col" className="rc-n">{w.cols.overdue}</th>
                <th scope="col" className="rc-n">{w.cols.invoices}</th>
                <th scope="col">{w.cols.oldest}</th>
                <th scope="col">{w.cols.decision}</th>
                <th scope="col">{w.cols.open}</th>
              </tr>
            </thead>
            <tbody>
              {p.rows.map((r, i) => {
                const links = rowLinks(r, caps);
                return (
                  <tr key={`${r.partner_id}-${i}`}>
                    <td className="rp-coll-who"><bdi>{r.partner}</bdi></td>
                    <td className="rc-n"><span className="num">{amountText(r.overdue_sar, amount)}</span></td>
                    <td className="rc-n"><span className="num">{r.invoices}</span></td>
                    <td>
                      {r.oldest_number && <bdi dir="ltr">{r.oldest_number}</bdi>}
                      {r.oldest_due && <small className="muted rp-coll-due">{fill(w.due, { date: `\u2066${day(r.oldest_due)}\u2069` })}</small>}
                    </td>
                    <td>
                      <span className={`pill ct-tone-${decisionTone(r.decision)}`}>{decisions[r.decision] ?? r.decision}</span>
                      {r.decision === "unmatched_check" && typeof r.balance_sar === "number" && (
                        <small className="muted rp-coll-due"><FillNodes text={w.balance} values={{ amount: <span className="num">{amountText(r.balance_sar, amount)}</span> }} /></small>
                      )}
                    </td>
                    <td className="rp-coll-open">
                      {links.mission && r.mission_id !== null && <Link className="link" href={links.mission}><RecordNo text={missionNo(r.mission_id)} /></Link>}
                      {links.statement && <Link className="link iv-noprint" href={links.statement}>{w.statement}</Link>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {belowMin && <p className="ib-note">{w.belowMin}</p>}
    </article>
  );
}
