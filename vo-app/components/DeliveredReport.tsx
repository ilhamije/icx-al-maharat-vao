"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Briefing } from "@/components/Briefing";
import { CollectionsReportView } from "@/components/CollectionsReport";
import { FillNodes, RecordNo } from "@/components/FillNodes";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fill } from "@/lib/findings";
import { formatDateTime } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import { INBOX_EVENT, isBriefingReport, routineNo, type InboxDetail } from "@/lib/schedules";

// How a delivered report of a kind is drawn, by kind. A briefing is drawn by the briefing page itself (below), so it is not in this table. The
// collections follow-up (S5) is its table: customer, overdue SAR, invoices, the oldest invoice, the decision, a link to the mission and to the
// statement. The heading above a view is not printed: a view that prints draws its own sheet, as the statement does (.iv-paper).
export type ReportViewProps = { item: InboxDetail };
export const REPORT_VIEWS: Partial<Record<string, (p: ReportViewProps) => React.ReactNode>> = {
  collections_followup: ({ item }) => <CollectionsReportView item={item} />,
};

type Failure = "notFound" | "failed";

// One report a routine delivered to me (GET /inbox/{id}; another person's report is "not found"). Opening it marks it read (POST
// /inbox/{id}/read), and "Needs you" on the Dashboard drops it at once. The copy is frozen: its figures are those of the moment the routine ran.
export function DeliveredReport({ id }: { id: string | null }) {
  const { t, lang } = useI18n();
  const w = t.reports.item;
  const { me } = useAuth();
  const canManage = me?.capabilities.includes("manage_routines") ?? false;
  const [item, setItem] = useState<InboxDetail | null>(null);
  const [failure, setFailure] = useState<Failure | null>(id ? null : "notFound");

  useEffect(() => {
    if (!id) return;
    let live = true;
    (async () => {
      try {
        const r = await apiFetch(`/inbox/${id}`);
        if (!r.ok) {
          if (live) setFailure(r.status === 404 ? "notFound" : "failed");
          return;
        }
        const got = (await r.json()) as InboxDetail;
        if (!live) return;
        setItem(got);
        if (!got.read_at) {
          const m = await apiFetch(`/inbox/${id}/read`, { method: "POST" });
          if (m.ok) window.dispatchEvent(new Event(INBOX_EVENT));
        }
      } catch {
        if (live) setFailure("failed");
      }
    })();
    return () => { live = false; };
  }, [id]);

  const back = <p className="rp-back iv-noprint"><Link className="link" href="/reports">{w.back}</Link></p>;
  if (!item) {
    return (
      <div className="ib rp">
        {back}
        {failure ? <p className={failure === "failed" ? "error" : "muted"} role={failure === "failed" ? "alert" : "status"}>{w[failure === "failed" ? "loadFailed" : "notFound"]}</p>
          : <p className="muted" role="status">{t.shell.loading}</p>}
      </div>
    );
  }

  const no = item.schedule_id !== null ? <RecordNo text={routineNo(item.schedule_id)} /> : null;
  const meta = (
    <p className="muted small rp-meta">
      {fill(w.delivered, { time: formatDateTime(item.created_at, lang) })}
      {no && <> · <FillNodes text={w.routine} values={{ no: canManage ? <Link className="link" href={`/reports/routines?r=${item.schedule_id}`}>{no}</Link> : no }} /></>}
      <br />{w.frozen}
    </p>
  );

  if (isBriefingReport(item.payload)) {
    return (
      <>
        {back}
        <Briefing data={item.payload.briefing} title={item.title} note={meta} />
      </>
    );
  }

  const view = REPORT_VIEWS[item.payload.kind];
  return (
    <div className="ib rp">
      {back}
      <header className="ib-head iv-noprint">
        <div className="ib-head-text">
          <h1 className="ib-title" dir="auto">{item.title}</h1>
          {meta}
        </div>
        {view && <button type="button" className="btn" onClick={() => window.print()}>{w.print}</button>}
      </header>
      {view ? view({ item }) : <p className="muted">{w.unknownKind}</p>}
    </div>
  );
}
